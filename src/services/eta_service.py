"""
ETA Prediction Service for DominiX AI Train Control System
"""
import asyncio
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
import json
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
from kafka import KafkaConsumer
import redis
from sqlalchemy import create_engine, text
from contextlib import asynccontextmanager

# Import our models and utilities
from models.eta_prediction.model_lstm import ETAPredictionLSTM
from utils.config import load_config, setup_logging
from data_pipeline.timetable_ingest import IndianRailwayDataIngester

logger = logging.getLogger(__name__)

class TrainStatusRequest(BaseModel):
    train_number: str
    current_station: str
    current_speed: float
    distance_traveled: float
    total_distance: float
    timestamp: datetime

class ETAPredictionResponse(BaseModel):
    train_number: str
    predicted_eta: datetime
    confidence: float
    delay_risk: str
    factors: List[str]

class ETAService:
    """
    ETA Prediction Service for real-time train arrival/departure predictions
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.model = None
        self.data_ingester = None
        self.redis_client = None
        self.db_engine = None
        self.kafka_consumer = None
        self.is_running = False
        
        # Initialize components
        self._setup_connections()
        self._load_model()
        
    def _setup_connections(self):
        """Setup database, Redis, and Kafka connections"""
        try:
            # Redis connection
            self.redis_client = redis.Redis(
                host=self.config['redis_host'],
                port=self.config['redis_port'],
                password=self.config.get('redis_password'),
                decode_responses=True
            )
            logger.info("Redis connection established for ETA service")
            
            # Database connection
            self.db_engine = create_engine(
                f"postgresql://{self.config['postgres_user']}:{self.config['postgres_password']}@{self.config['postgres_host']}:{self.config['postgres_port']}/{self.config['postgres_db']}"
            )
            logger.info("Database connection established for ETA service")
            
            # Kafka consumer for real-time train data
            self.kafka_consumer = KafkaConsumer(
                self.config['kafka_topic_train_data'],
                bootstrap_servers=self.config['kafka_bootstrap_servers'],
                value_deserializer=lambda m: json.loads(m.decode('utf-8')),
                auto_offset_reset='latest',
                enable_auto_commit=True
            )
            logger.info("Kafka consumer initialized for ETA service")
            
        except Exception as e:
            logger.error(f"Error setting up connections: {e}")
            
    def _load_model(self):
        """Load the trained ETA prediction model"""
        try:
            model_config = {
                'sequence_length': 60,
                'n_outputs': 1,
                'epochs': 100,
                'batch_size': 32,
                'checkpoint_path': self.config['model_eta_checkpoint_path']
            }
            
            self.model = ETAPredictionLSTM(model_config)
            
            # Try to load existing model
            try:
                self.model.load_model(self.config['model_eta_checkpoint_path'])
                logger.info("Loaded existing ETA prediction model")
            except:
                logger.warning("No existing model found, will train new model when data is available")
                
        except Exception as e:
            logger.error(f"Error loading ETA model: {e}")
            
    async def predict_eta(self, train_status: TrainStatusRequest) -> ETAPredictionResponse:
        """
        Predict ETA for a train based on current status
        
        Args:
            train_status: Current train status information
            
        Returns:
            ETA prediction with confidence and risk assessment
        """
        try:
            if not self.model or not self.model.model:
                raise HTTPException(status_code=503, detail="ETA model not available")
            
            # Prepare features for prediction
            features = self._prepare_prediction_features(train_status)
            
            # Make prediction
            eta_minutes = self.model.predict_eta(features)[0]
            predicted_eta = datetime.now() + timedelta(minutes=eta_minutes)
            
            # Calculate confidence based on various factors
            confidence = self._calculate_confidence(train_status, eta_minutes)
            
            # Assess delay risk
            delay_risk = self._assess_delay_risk(train_status, eta_minutes)
            
            # Identify contributing factors
            factors = self._identify_factors(train_status)
            
            # Cache prediction
            cache_key = f"eta_prediction:{train_status.train_number}"
            prediction_data = {
                'predicted_eta': predicted_eta.isoformat(),
                'confidence': confidence,
                'delay_risk': delay_risk,
                'factors': factors,
                'timestamp': datetime.now().isoformat()
            }
            
            if self.redis_client:
                self.redis_client.setex(cache_key, 300, json.dumps(prediction_data))
            
            return ETAPredictionResponse(
                train_number=train_status.train_number,
                predicted_eta=predicted_eta,
                confidence=confidence,
                delay_risk=delay_risk,
                factors=factors
            )
            
        except Exception as e:
            logger.error(f"Error predicting ETA: {e}")
            raise HTTPException(status_code=500, detail=f"ETA prediction failed: {str(e)}")
    
    def _prepare_prediction_features(self, train_status: TrainStatusRequest) -> np.ndarray:
        """Prepare features for ETA prediction"""
        # Get historical data for this train
        historical_data = self._get_historical_data(train_status.train_number)
        
        if len(historical_data) == 0:
            # If no historical data, use current status only
            features = np.array([[
                train_status.current_speed,
                train_status.distance_traveled,
                train_status.total_distance - train_status.distance_traveled,
                train_status.distance_traveled / train_status.total_distance,
                0,  # schedule_delay (unknown)
                0,  # cumulative_delay (unknown)
                datetime.now().hour,
                datetime.now().weekday(),
                1 if datetime.now().weekday() >= 5 else 0,  # is_weekend
                0,  # train_type_encoded (default)
                0   # route_encoded (default)
            ]])
        else:
            # Use recent historical data
            recent_data = historical_data.tail(10)  # Last 10 records
            features = recent_data[self.model.feature_columns].values
            
            # Add current status as latest record
            current_features = np.array([[
                train_status.current_speed,
                train_status.distance_traveled,
                train_status.total_distance - train_status.distance_traveled,
                train_status.distance_traveled / train_status.total_distance,
                0,  # schedule_delay (unknown)
                0,  # cumulative_delay (unknown)
                datetime.now().hour,
                datetime.now().weekday(),
                1 if datetime.now().weekday() >= 5 else 0,
                0,  # train_type_encoded
                0   # route_encoded
            ]])
            
            features = np.vstack([features, current_features])
        
        return features
    
    def _get_historical_data(self, train_number: str) -> pd.DataFrame:
        """Get historical data for a train"""
        try:
            if not self.db_engine:
                return pd.DataFrame()
                
            query = """
            SELECT * FROM train_movement_data 
            WHERE train_number = :train_number 
            ORDER BY timestamp DESC 
            LIMIT 100
            """
            
            with self.db_engine.connect() as conn:
                result = conn.execute(text(query), {'train_number': train_number})
                data = result.fetchall()
                
            if not data:
                return pd.DataFrame()
                
            return pd.DataFrame(data)
            
        except Exception as e:
            logger.error(f"Error getting historical data: {e}")
            return pd.DataFrame()
    
    def _calculate_confidence(self, train_status: TrainStatusRequest, eta_minutes: float) -> float:
        """Calculate prediction confidence based on various factors"""
        confidence = 0.8  # Base confidence
        
        # Adjust based on data availability
        historical_data = self._get_historical_data(train_status.train_number)
        if len(historical_data) > 50:
            confidence += 0.1
        elif len(historical_data) > 10:
            confidence += 0.05
        
        # Adjust based on current speed stability
        if train_status.current_speed > 0:
            confidence += 0.05
        
        # Adjust based on journey progress
        progress = train_status.distance_traveled / train_status.total_distance
        if 0.1 < progress < 0.9:  # Mid-journey predictions are more reliable
            confidence += 0.05
        
        # Adjust based on time of day (rush hours are less predictable)
        hour = datetime.now().hour
        if 7 <= hour <= 9 or 17 <= hour <= 19:  # Rush hours
            confidence -= 0.1
        
        return max(0.1, min(1.0, confidence)) * 100
    
    def _assess_delay_risk(self, train_status: TrainStatusRequest, eta_minutes: float) -> str:
        """Assess the risk of delay based on current conditions"""
        # Get scheduled arrival time (would come from schedule data)
        scheduled_eta = self._get_scheduled_eta(train_status.train_number, train_status.current_station)
        
        if not scheduled_eta:
            return "Unknown"
        
        predicted_eta = datetime.now() + timedelta(minutes=eta_minutes)
        delay_minutes = (predicted_eta - scheduled_eta).total_seconds() / 60
        
        if delay_minutes <= 5:
            return "Low"
        elif delay_minutes <= 15:
            return "Medium"
        else:
            return "High"
    
    def _get_scheduled_eta(self, train_number: str, current_station: str) -> Optional[datetime]:
        """Get scheduled arrival time for a train at current station"""
        try:
            if not self.db_engine:
                return None
                
            query = """
            SELECT arrival_time FROM train_schedules ts
            JOIN jsonb_array_elements(ts.route_data) AS route ON true
            WHERE ts.train_number = :train_number 
            AND route->>'station_code' = :station_code
            """
            
            with self.db_engine.connect() as conn:
                result = conn.execute(text(query), {
                    'train_number': train_number,
                    'station_code': current_station
                })
                row = result.fetchone()
                
            if row:
                return datetime.fromisoformat(row[0])
            return None
            
        except Exception as e:
            logger.error(f"Error getting scheduled ETA: {e}")
            return None
    
    def _identify_factors(self, train_status: TrainStatusRequest) -> List[str]:
        """Identify factors affecting the ETA prediction"""
        factors = []
        
        # Speed factor
        if train_status.current_speed < 30:
            factors.append("Low speed")
        elif train_status.current_speed > 80:
            factors.append("High speed")
        
        # Progress factor
        progress = train_status.distance_traveled / train_status.total_distance
        if progress < 0.1:
            factors.append("Early journey")
        elif progress > 0.9:
            factors.append("Near destination")
        
        # Time factor
        hour = datetime.now().hour
        if 7 <= hour <= 9 or 17 <= hour <= 19:
            factors.append("Rush hour")
        
        # Weekend factor
        if datetime.now().weekday() >= 5:
            factors.append("Weekend")
        
        return factors if factors else ["Normal conditions"]
    
    async def batch_predict_etas(self, train_statuses: List[TrainStatusRequest]) -> List[ETAPredictionResponse]:
        """Predict ETAs for multiple trains in batch"""
        predictions = []
        
        for train_status in train_statuses:
            try:
                prediction = await self.predict_eta(train_status)
                predictions.append(prediction)
            except Exception as e:
                logger.error(f"Error predicting ETA for train {train_status.train_number}: {e}")
                # Add error prediction
                predictions.append(ETAPredictionResponse(
                    train_number=train_status.train_number,
                    predicted_eta=datetime.now(),
                    confidence=0.0,
                    delay_risk="Error",
                    factors=["Prediction error"]
                ))
        
        return predictions
    
    async def start_real_time_monitoring(self):
        """Start real-time monitoring of train data from Kafka"""
        logger.info("Starting real-time ETA monitoring...")
        self.is_running = True
        
        try:
            for message in self.kafka_consumer:
                if not self.is_running:
                    break
                    
                try:
                    train_data = message.value
                    
                    # Convert to TrainStatusRequest
                    train_status = TrainStatusRequest(
                        train_number=train_data['train_number'],
                        current_station=train_data['current_station'],
                        current_speed=train_data['current_speed'],
                        distance_traveled=train_data['distance_traveled'],
                        total_distance=train_data['total_distance'],
                        timestamp=datetime.fromisoformat(train_data['timestamp'])
                    )
                    
                    # Make prediction
                    prediction = await self.predict_eta(train_status)
                    
                    # Send prediction to output topic
                    self._send_prediction_to_kafka(prediction)
                    
                except Exception as e:
                    logger.error(f"Error processing train data: {e}")
                    
        except Exception as e:
            logger.error(f"Error in real-time monitoring: {e}")
        finally:
            self.kafka_consumer.close()
    
    def _send_prediction_to_kafka(self, prediction: ETAPredictionResponse):
        """Send ETA prediction to Kafka output topic"""
        try:
            from kafka import KafkaProducer
            
            producer = KafkaProducer(
                bootstrap_servers=self.config['kafka_bootstrap_servers'],
                value_serializer=lambda v: json.dumps(v).encode('utf-8')
            )
            
            prediction_data = {
                'train_number': prediction.train_number,
                'predicted_eta': prediction.predicted_eta.isoformat(),
                'confidence': prediction.confidence,
                'delay_risk': prediction.delay_risk,
                'factors': prediction.factors,
                'timestamp': datetime.now().isoformat()
            }
            
            producer.send(
                self.config['kafka_topic_eta_predictions'],
                value=prediction_data,
                key=prediction.train_number.encode('utf-8')
            )
            producer.flush()
            
        except Exception as e:
            logger.error(f"Error sending prediction to Kafka: {e}")
    
    def stop(self):
        """Stop the ETA service"""
        self.is_running = False
        if self.kafka_consumer:
            self.kafka_consumer.close()
        logger.info("ETA service stopped")

# FastAPI application
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    config = load_config()
    eta_service = ETAService(config.__dict__)
    app.state.eta_service = eta_service
    
    # Start background monitoring task
    monitoring_task = asyncio.create_task(eta_service.start_real_time_monitoring())
    app.state.monitoring_task = monitoring_task
    
    yield
    
    # Shutdown
    eta_service.stop()
    monitoring_task.cancel()

app = FastAPI(title="DominiX ETA Prediction Service", lifespan=lifespan)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/predict-eta", response_model=ETAPredictionResponse)
async def predict_eta(train_status: TrainStatusRequest):
    """Predict ETA for a single train"""
    eta_service = app.state.eta_service
    return await eta_service.predict_eta(train_status)

@app.post("/predict-etas-batch", response_model=List[ETAPredictionResponse])
async def predict_etas_batch(train_statuses: List[TrainStatusRequest]):
    """Predict ETAs for multiple trains"""
    eta_service = app.state.eta_service
    return await eta_service.batch_predict_etas(train_statuses)

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    eta_service = app.state.eta_service
    return {
        "status": "healthy",
        "model_loaded": eta_service.model is not None and eta_service.model.model is not None,
        "redis_connected": eta_service.redis_client is not None,
        "database_connected": eta_service.db_engine is not None
    }

@app.get("/predictions/{train_number}")
async def get_cached_prediction(train_number: str):
    """Get cached ETA prediction for a train"""
    eta_service = app.state.eta_service
    cache_key = f"eta_prediction:{train_number}"
    
    if eta_service.redis_client:
        cached_data = eta_service.redis_client.get(cache_key)
        if cached_data:
            return json.loads(cached_data)
    
    raise HTTPException(status_code=404, detail="No cached prediction found")

def start_eta_service(config):
    """Start the ETA service"""
    setup_logging()
    logger.info("Starting DominiX ETA Prediction Service...")
    
    uvicorn.run(
        app,
        host=config.api_host,
        port=config.api_port,
        log_level=config.log_level.lower()
    )

if __name__ == "__main__":
    config = load_config()
    start_eta_service(config)
