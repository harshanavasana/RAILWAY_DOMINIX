"""
Signal Detection Service for DominiX AI Train Control System
"""
import asyncio
import logging
import cv2
import numpy as np
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
import json
from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
from kafka import KafkaProducer, KafkaConsumer
import redis
from sqlalchemy import create_engine, text
from contextlib import asynccontextmanager
import base64
from io import BytesIO
from PIL import Image

# Import our signal detection model
from models.signal_frsign.train_signal import SignalDetector
from utils.config import load_config, setup_logging

logger = logging.getLogger(__name__)

class SignalStatus(BaseModel):
    signal_id: str
    signal_type: str
    status: str  # 'active', 'inactive', 'fault'
    confidence: float
    location: Dict[str, float]  # lat, lng
    timestamp: datetime
    description: str

class SignalDetectionRequest(BaseModel):
    image_data: str  # Base64 encoded image
    signal_id: str
    location: Dict[str, float]
    timestamp: Optional[datetime] = None

class SignalDetectionResponse(BaseModel):
    signal_id: str
    predicted_class: str
    confidence: float
    description: str
    top3_predictions: List[Dict[str, Any]]
    processing_time_ms: float

class SignalService:
    """
    Signal Detection Service for real-time railway signal monitoring
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.signal_detector = None
        self.redis_client = None
        self.db_engine = None
        self.kafka_producer = None
        self.kafka_consumer = None
        self.is_running = False
        self.signal_status_cache = {}
        
        # Initialize components
        self._setup_connections()
        self._load_signal_model()
        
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
            logger.info("Redis connection established for Signal service")
            
            # Database connection
            self.db_engine = create_engine(
                f"postgresql://{self.config['postgres_user']}:{self.config['postgres_password']}@{self.config['postgres_host']}:{self.config['postgres_port']}/{self.config['postgres_db']}"
            )
            logger.info("Database connection established for Signal service")
            
            # Kafka producer
            self.kafka_producer = KafkaProducer(
                bootstrap_servers=self.config['kafka_bootstrap_servers'],
                value_serializer=lambda v: json.dumps(v).encode('utf-8'),
                key_serializer=lambda k: k.encode('utf-8') if k else None
            )
            
            # Kafka consumer for signal images
            self.kafka_consumer = KafkaConsumer(
                self.config['kafka_topic_signals'],
                bootstrap_servers=self.config['kafka_bootstrap_servers'],
                value_deserializer=lambda m: json.loads(m.decode('utf-8')),
                auto_offset_reset='latest',
                enable_auto_commit=True
            )
            logger.info("Kafka connections established for Signal service")
            
        except Exception as e:
            logger.error(f"Error setting up connections: {e}")
            
    def _load_signal_model(self):
        """Load the trained signal detection model"""
        try:
            model_config = {
                'checkpoint_path': self.config['model_signal_checkpoint_path'],
                'batch_size': 1,  # Real-time processing
                'epochs': 1  # Not used for inference
            }
            
            self.signal_detector = SignalDetector(model_config)
            
            # Try to load existing model
            try:
                self.signal_detector.load_model(self.config['model_signal_checkpoint_path'])
                logger.info("Loaded existing signal detection model")
            except Exception as e:
                logger.warning(f"No existing signal model found: {e}")
                logger.info("Please train the signal detection model first using train_signal.py")
                
        except Exception as e:
            logger.error(f"Error loading signal model: {e}")
    
    async def detect_signal(self, detection_request: SignalDetectionRequest) -> SignalDetectionResponse:
        """
        Detect signal from image data
        
        Args:
            detection_request: Signal detection request with image data
            
        Returns:
            Signal detection results
        """
        start_time = datetime.now()
        
        try:
            if not self.signal_detector or not self.signal_detector.model:
                raise HTTPException(status_code=503, detail="Signal detection model not available")
            
            # Decode base64 image
            image_data = base64.b64decode(detection_request.image_data)
            image = Image.open(BytesIO(image_data))
            image_array = np.array(image)
            
            # Make prediction
            prediction = self.signal_detector.predict_signal(image_array)
            
            # Calculate processing time
            processing_time = (datetime.now() - start_time).total_seconds() * 1000
            
            # Create response
            response = SignalDetectionResponse(
                signal_id=detection_request.signal_id,
                predicted_class=prediction['predicted_class'],
                confidence=prediction['confidence'],
                description=prediction['description'],
                top3_predictions=prediction['top3_predictions'],
                processing_time_ms=processing_time
            )
            
            # Cache the result
            self._cache_signal_status(detection_request.signal_id, response)
            
            # Store in database
            await self._store_signal_detection(detection_request, response)
            
            # Send to Kafka for real-time updates
            self._send_signal_update(detection_request.signal_id, response)
            
            return response
            
        except Exception as e:
            logger.error(f"Error detecting signal: {e}")
            raise HTTPException(status_code=500, detail=f"Signal detection failed: {str(e)}")
    
    def _cache_signal_status(self, signal_id: str, detection_result: SignalDetectionResponse):
        """Cache signal status in Redis"""
        try:
            signal_status = {
                'signal_id': signal_id,
                'signal_type': detection_result.predicted_class,
                'status': 'active' if detection_result.confidence > 0.7 else 'uncertain',
                'confidence': detection_result.confidence,
                'description': detection_result.description,
                'timestamp': datetime.now().isoformat(),
                'processing_time_ms': detection_result.processing_time_ms
            }
            
            cache_key = f"signal_status:{signal_id}"
            if self.redis_client:
                self.redis_client.setex(cache_key, 300, json.dumps(signal_status))  # 5 minute cache
            
            self.signal_status_cache[signal_id] = signal_status
            
        except Exception as e:
            logger.error(f"Error caching signal status: {e}")
    
    async def _store_signal_detection(self, request: SignalDetectionRequest, response: SignalDetectionResponse):
        """Store signal detection result in database"""
        try:
            if not self.db_engine:
                return
                
            # Create signal detection table if not exists
            create_table_query = """
            CREATE TABLE IF NOT EXISTS signal_detections (
                id SERIAL PRIMARY KEY,
                signal_id VARCHAR(50),
                predicted_class VARCHAR(50),
                confidence FLOAT,
                description TEXT,
                location_lat FLOAT,
                location_lng FLOAT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                processing_time_ms FLOAT
            );
            """
            
            with self.db_engine.connect() as conn:
                conn.execute(text(create_table_query))
                conn.commit()
            
            # Insert detection result
            insert_query = """
            INSERT INTO signal_detections 
            (signal_id, predicted_class, confidence, description, location_lat, location_lng, processing_time_ms)
            VALUES (:signal_id, :predicted_class, :confidence, :description, :location_lat, :location_lng, :processing_time_ms)
            """
            
            with self.db_engine.connect() as conn:
                conn.execute(text(insert_query), {
                    'signal_id': request.signal_id,
                    'predicted_class': response.predicted_class,
                    'confidence': response.confidence,
                    'description': response.description,
                    'location_lat': request.location.get('lat', 0.0),
                    'location_lng': request.location.get('lng', 0.0),
                    'processing_time_ms': response.processing_time_ms
                })
                conn.commit()
                
            logger.debug(f"Stored signal detection for {request.signal_id}")
            
        except Exception as e:
            logger.error(f"Database error storing signal detection: {e}")
    
    def _send_signal_update(self, signal_id: str, detection_result: SignalDetectionResponse):
        """Send signal update to Kafka"""
        try:
            update_data = {
                'signal_id': signal_id,
                'signal_type': detection_result.predicted_class,
                'status': 'active' if detection_result.confidence > 0.7 else 'uncertain',
                'confidence': detection_result.confidence,
                'description': detection_result.description,
                'timestamp': datetime.now().isoformat(),
                'processing_time_ms': detection_result.processing_time_ms
            }
            
            self.kafka_producer.send(
                'signal_updates',
                value=update_data,
                key=signal_id.encode('utf-8')
            )
            self.kafka_producer.flush()
            
        except Exception as e:
            logger.error(f"Error sending signal update to Kafka: {e}")
    
    async def get_signal_status(self, signal_id: str) -> Optional[Dict[str, Any]]:
        """Get current signal status"""
        try:
            # Check cache first
            if signal_id in self.signal_status_cache:
                return self.signal_status_cache[signal_id]
            
            # Check Redis
            cache_key = f"signal_status:{signal_id}"
            if self.redis_client:
                cached_data = self.redis_client.get(cache_key)
                if cached_data:
                    return json.loads(cached_data)
            
            # Check database for latest detection
            if self.db_engine:
                query = """
                SELECT * FROM signal_detections 
                WHERE signal_id = :signal_id 
                ORDER BY timestamp DESC 
                LIMIT 1
                """
                
                with self.db_engine.connect() as conn:
                    result = conn.execute(text(query), {'signal_id': signal_id})
                    row = result.fetchone()
                    
                if row:
                    return {
                        'signal_id': row.signal_id,
                        'signal_type': row.predicted_class,
                        'status': 'active' if row.confidence > 0.7 else 'uncertain',
                        'confidence': row.confidence,
                        'description': row.description,
                        'timestamp': row.timestamp.isoformat(),
                        'location': {
                            'lat': row.location_lat,
                            'lng': row.location_lng
                        }
                    }
            
            return None
            
        except Exception as e:
            logger.error(f"Error getting signal status: {e}")
            return None
    
    async def get_all_signals_status(self) -> List[Dict[str, Any]]:
        """Get status of all monitored signals"""
        try:
            signals = []
            
            # Get from cache
            for signal_id, status in self.signal_status_cache.items():
                signals.append(status)
            
            # Get from database for signals not in cache
            if self.db_engine:
                query = """
                SELECT DISTINCT ON (signal_id) 
                signal_id, predicted_class, confidence, description, timestamp, location_lat, location_lng
                FROM signal_detections 
                ORDER BY signal_id, timestamp DESC
                """
                
                with self.db_engine.connect() as conn:
                    result = conn.execute(text(query))
                    rows = result.fetchall()
                    
                for row in rows:
                    if row.signal_id not in self.signal_status_cache:
                        signals.append({
                            'signal_id': row.signal_id,
                            'signal_type': row.predicted_class,
                            'status': 'active' if row.confidence > 0.7 else 'uncertain',
                            'confidence': row.confidence,
                            'description': row.description,
                            'timestamp': row.timestamp.isoformat(),
                            'location': {
                                'lat': row.location_lat,
                                'lng': row.location_lng
                            }
                        })
            
            return signals
            
        except Exception as e:
            logger.error(f"Error getting all signals status: {e}")
            return []
    
    async def start_real_time_monitoring(self):
        """Start real-time monitoring of signal images from Kafka"""
        logger.info("Starting real-time signal monitoring...")
        self.is_running = True
        
        try:
            for message in self.kafka_consumer:
                if not self.is_running:
                    break
                    
                try:
                    signal_data = message.value
                    
                    # Convert to detection request
                    detection_request = SignalDetectionRequest(
                        image_data=signal_data['image_data'],
                        signal_id=signal_data['signal_id'],
                        location=signal_data.get('location', {'lat': 0.0, 'lng': 0.0}),
                        timestamp=datetime.fromisoformat(signal_data.get('timestamp', datetime.now().isoformat()))
                    )
                    
                    # Process signal detection
                    detection_result = await self.detect_signal(detection_request)
                    
                    logger.debug(f"Processed signal detection for {detection_request.signal_id}: {detection_result.predicted_class} ({detection_result.confidence:.2f})")
                    
                except Exception as e:
                    logger.error(f"Error processing signal data: {e}")
                    
        except Exception as e:
            logger.error(f"Error in real-time signal monitoring: {e}")
        finally:
            if self.kafka_consumer:
                self.kafka_consumer.close()
    
    def stop(self):
        """Stop the signal service"""
        self.is_running = False
        if self.kafka_consumer:
            self.kafka_consumer.close()
        if self.kafka_producer:
            self.kafka_producer.close()
        logger.info("Signal service stopped")

# FastAPI application
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    config = load_config()
    signal_service = SignalService(config.__dict__)
    app.state.signal_service = signal_service
    
    # Start background monitoring task
    monitoring_task = asyncio.create_task(signal_service.start_real_time_monitoring())
    app.state.monitoring_task = monitoring_task
    
    yield
    
    # Shutdown
    signal_service.stop()
    monitoring_task.cancel()

app = FastAPI(title="DominiX Signal Detection Service", lifespan=lifespan)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/detect-signal", response_model=SignalDetectionResponse)
async def detect_signal(detection_request: SignalDetectionRequest):
    """Detect signal from image data"""
    signal_service = app.state.signal_service
    return await signal_service.detect_signal(detection_request)

@app.get("/signal-status/{signal_id}")
async def get_signal_status(signal_id: str):
    """Get current status of a specific signal"""
    signal_service = app.state.signal_service
    status = await signal_service.get_signal_status(signal_id)
    if status is None:
        raise HTTPException(status_code=404, detail="Signal not found")
    return status

@app.get("/signals")
async def get_all_signals():
    """Get status of all monitored signals"""
    signal_service = app.state.signal_service
    return await signal_service.get_all_signals_status()

@app.post("/upload-signal-image")
async def upload_signal_image(
    file: UploadFile = File(...),
    signal_id: str = None,
    location_lat: float = 0.0,
    location_lng: float = 0.0
):
    """Upload signal image for detection"""
    try:
        # Read image file
        image_data = await file.read()
        
        # Convert to base64
        image_base64 = base64.b64encode(image_data).decode('utf-8')
        
        # Create detection request
        detection_request = SignalDetectionRequest(
            image_data=image_base64,
            signal_id=signal_id or f"signal_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            location={'lat': location_lat, 'lng': location_lng}
        )
        
        # Process detection
        signal_service = app.state.signal_service
        result = await signal_service.detect_signal(detection_request)
        
        return result
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Image processing failed: {str(e)}")

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    signal_service = app.state.signal_service
    return {
        "status": "healthy",
        "model_loaded": signal_service.signal_detector is not None and signal_service.signal_detector.model is not None,
        "redis_connected": signal_service.redis_client is not None,
        "database_connected": signal_service.db_engine is not None,
        "signals_monitored": len(signal_service.signal_status_cache)
    }

def start_signal_service(config):
    """Start the signal service"""
    setup_logging()
    logger.info("Starting DominiX Signal Detection Service...")
    
    uvicorn.run(
        app,
        host=config.api_host,
        port=8002,  # Different port for signal service
        log_level=config.log_level.lower()
    )

if __name__ == "__main__":
    config = load_config()
    start_signal_service(config)
