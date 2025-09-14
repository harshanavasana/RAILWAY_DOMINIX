"""
LSTM-based ETA (Estimated Time of Arrival) prediction model for Indian Railways
"""
import numpy as np
import pandas as pd
import tensorflow as tf
from tensorflow.keras.models import Sequential, Model
from tensorflow.keras.layers import LSTM, Dense, Dropout, Input, Concatenate, BatchNormalization
from tensorflow.keras.optimizers import Adam
from tensorflow.keras.callbacks import EarlyStopping, ModelCheckpoint, ReduceLROnPlateau
from sklearn.preprocessing import MinMaxScaler, LabelEncoder
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
import logging
from typing import Tuple, Dict, Any, List
import joblib
from pathlib import Path

logger = logging.getLogger(__name__)

class ETAPredictionLSTM:
    """
    LSTM model for predicting train arrival/departure times
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.model = None
        self.scaler_features = MinMaxScaler()
        self.scaler_target = MinMaxScaler()
        self.label_encoders = {}
        self.feature_columns = []
        self.target_column = 'eta_minutes'
        
        # Model hyperparameters
        self.sequence_length = config.get('sequence_length', 60)  # 60 minutes of historical data
        self.n_features = 0
        self.n_outputs = config.get('n_outputs', 1)  # Predict next 1 time step
        
    def prepare_features(self, df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """
        Prepare features for LSTM model
        
        Args:
            df: DataFrame with train movement data
            
        Returns:
            X: Feature sequences for LSTM
            y: Target values
        """
        # Feature engineering for railway ETA prediction
        df = df.copy()
        
        # Create temporal features
        df['hour'] = pd.to_datetime(df['timestamp']).dt.hour
        df['day_of_week'] = pd.to_datetime(df['timestamp']).dt.dayofweek
        df['is_weekend'] = df['day_of_week'].isin([5, 6]).astype(int)
        
        # Calculate running averages
        df['avg_speed_1h'] = df['speed'].rolling(window=6, min_periods=1).mean()  # 6 * 10min = 1h
        df['avg_speed_30min'] = df['speed'].rolling(window=3, min_periods=1).mean()
        
        # Distance-based features
        df['distance_remaining'] = df['total_distance'] - df['distance_traveled']
        df['progress_ratio'] = df['distance_traveled'] / df['total_distance']
        
        # Delay features
        df['schedule_delay'] = df['actual_time'] - df['scheduled_time']
        df['cumulative_delay'] = df['schedule_delay'].cumsum()
        
        # Weather and external factors (if available)
        if 'weather_condition' in df.columns:
            le_weather = LabelEncoder()
            df['weather_encoded'] = le_weather.fit_transform(df['weather_condition'])
            self.label_encoders['weather'] = le_weather
        
        # Select feature columns
        feature_columns = [
            'speed', 'avg_speed_1h', 'avg_speed_30min',
            'distance_remaining', 'progress_ratio',
            'schedule_delay', 'cumulative_delay',
            'hour', 'day_of_week', 'is_weekend',
            'train_type_encoded', 'route_encoded'
        ]
        
        # Add weather if available
        if 'weather_encoded' in df.columns:
            feature_columns.append('weather_encoded')
            
        # Encode categorical variables
        if 'train_type' in df.columns:
            le_train_type = LabelEncoder()
            df['train_type_encoded'] = le_train_type.fit_transform(df['train_type'])
            self.label_encoders['train_type'] = le_train_type
            
        if 'route_id' in df.columns:
            le_route = LabelEncoder()
            df['route_encoded'] = le_route.fit_transform(df['route_id'])
            self.label_encoders['route'] = le_route
        
        self.feature_columns = [col for col in feature_columns if col in df.columns]
        
        # Prepare features and target
        features = df[self.feature_columns].values
        target = df[self.target_column].values if self.target_column in df.columns else None
        
        # Scale features
        features_scaled = self.scaler_features.fit_transform(features)
        
        if target is not None:
            target_scaled = self.scaler_target.fit_transform(target.reshape(-1, 1))
        else:
            target_scaled = None
            
        return features_scaled, target_scaled
    
    def create_sequences(self, features: np.ndarray, targets: np.ndarray = None) -> Tuple[np.ndarray, np.ndarray]:
        """
        Create sequences for LSTM training
        
        Args:
            features: Scaled feature data
            targets: Scaled target data
            
        Returns:
            X: Input sequences
            y: Target sequences
        """
        X, y = [], []
        
        for i in range(self.sequence_length, len(features)):
            X.append(features[i-self.sequence_length:i])
            if targets is not None:
                y.append(targets[i])
                
        return np.array(X), np.array(y)
    
    def build_model(self, input_shape: Tuple[int, int]) -> Model:
        """
        Build LSTM model architecture
        
        Args:
            input_shape: (sequence_length, n_features)
            
        Returns:
            Compiled Keras model
        """
        model = Sequential([
            Input(shape=input_shape, name='lstm_input'),
            
            # First LSTM layer with return sequences
            LSTM(128, return_sequences=True, dropout=0.2, recurrent_dropout=0.2),
            BatchNormalization(),
            
            # Second LSTM layer
            LSTM(64, return_sequences=True, dropout=0.2, recurrent_dropout=0.2),
            BatchNormalization(),
            
            # Third LSTM layer
            LSTM(32, dropout=0.2, recurrent_dropout=0.2),
            BatchNormalization(),
            
            # Dense layers
            Dense(64, activation='relu'),
            Dropout(0.3),
            Dense(32, activation='relu'),
            Dropout(0.2),
            Dense(self.n_outputs, activation='linear', name='eta_prediction')
        ])
        
        # Compile model
        model.compile(
            optimizer=Adam(learning_rate=0.001),
            loss='mse',
            metrics=['mae', 'mape']
        )
        
        return model
    
    def train(self, X_train: np.ndarray, y_train: np.ndarray, 
              X_val: np.ndarray = None, y_val: np.ndarray = None) -> Dict[str, Any]:
        """
        Train the LSTM model
        
        Args:
            X_train: Training sequences
            y_train: Training targets
            X_val: Validation sequences
            y_val: Validation targets
            
        Returns:
            Training history
        """
        # Build model
        input_shape = (X_train.shape[1], X_train.shape[2])
        self.model = self.build_model(input_shape)
        
        # Callbacks
        callbacks = [
            EarlyStopping(patience=20, restore_best_weights=True, monitor='val_loss'),
            ReduceLROnPlateau(factor=0.5, patience=10, min_lr=1e-7),
            ModelCheckpoint(
                filepath=self.config.get('checkpoint_path', './models/eta_lstm_best.h5'),
                save_best_only=True,
                monitor='val_loss'
            )
        ]
        
        # Training
        validation_data = (X_val, y_val) if X_val is not None else None
        
        history = self.model.fit(
            X_train, y_train,
            validation_data=validation_data,
            epochs=self.config.get('epochs', 100),
            batch_size=self.config.get('batch_size', 32),
            callbacks=callbacks,
            verbose=1
        )
        
        return history.history
    
    def predict(self, X: np.ndarray) -> np.ndarray:
        """
        Make predictions
        
        Args:
            X: Input sequences
            
        Returns:
            Predictions (scaled)
        """
        if self.model is None:
            raise ValueError("Model not trained. Call train() first.")
            
        predictions = self.model.predict(X)
        return predictions
    
    def predict_eta(self, features: np.ndarray) -> np.ndarray:
        """
        Predict ETA and return unscaled values
        
        Args:
            features: Feature data
            
        Returns:
            ETA predictions in minutes
        """
        # Scale features
        features_scaled = self.scaler_features.transform(features)
        
        # Create sequence
        if len(features_scaled) < self.sequence_length:
            # Pad with zeros if not enough history
            padding = np.zeros((self.sequence_length - len(features_scaled), features_scaled.shape[1]))
            features_scaled = np.vstack([padding, features_scaled])
        
        # Reshape for prediction
        X = features_scaled[-self.sequence_length:].reshape(1, self.sequence_length, -1)
        
        # Predict
        predictions_scaled = self.predict(X)
        
        # Inverse transform
        predictions = self.scaler_target.inverse_transform(predictions_scaled)
        
        return predictions.flatten()
    
    def evaluate(self, X_test: np.ndarray, y_test: np.ndarray) -> Dict[str, float]:
        """
        Evaluate model performance
        
        Args:
            X_test: Test sequences
            y_test: Test targets
            
        Returns:
            Evaluation metrics
        """
        # Predictions
        y_pred_scaled = self.predict(X_test)
        y_pred = self.scaler_target.inverse_transform(y_pred_scaled)
        y_true = self.scaler_target.inverse_transform(y_test)
        
        # Metrics
        mae = mean_absolute_error(y_true, y_pred)
        mse = mean_squared_error(y_true, y_pred)
        rmse = np.sqrt(mse)
        r2 = r2_score(y_true, y_pred)
        
        # Mean Absolute Percentage Error
        mape = np.mean(np.abs((y_true - y_pred) / y_true)) * 100
        
        metrics = {
            'mae': mae,
            'mse': mse,
            'rmse': rmse,
            'r2': r2,
            'mape': mape
        }
        
        logger.info(f"Model Evaluation - MAE: {mae:.2f}, RMSE: {rmse:.2f}, R²: {r2:.3f}, MAPE: {mape:.2f}%")
        
        return metrics
    
    def save_model(self, model_path: str):
        """
        Save trained model and scalers
        
        Args:
            model_path: Path to save model
        """
        model_path = Path(model_path)
        model_path.mkdir(parents=True, exist_ok=True)
        
        # Save model
        if self.model:
            self.model.save(model_path / 'lstm_model.h5')
            
        # Save scalers and encoders
        joblib.dump(self.scaler_features, model_path / 'scaler_features.pkl')
        joblib.dump(self.scaler_target, model_path / 'scaler_target.pkl')
        joblib.dump(self.label_encoders, model_path / 'label_encoders.pkl')
        joblib.dump(self.feature_columns, model_path / 'feature_columns.pkl')
        
        logger.info(f"Model saved to {model_path}")
    
    def load_model(self, model_path: str):
        """
        Load trained model and scalers
        
        Args:
            model_path: Path to load model from
        """
        model_path = Path(model_path)
        
        # Load model
        self.model = tf.keras.models.load_model(model_path / 'lstm_model.h5')
        
        # Load scalers and encoders
        self.scaler_features = joblib.load(model_path / 'scaler_features.pkl')
        self.scaler_target = joblib.load(model_path / 'scaler_target.pkl')
        self.label_encoders = joblib.load(model_path / 'label_encoders.pkl')
        self.feature_columns = joblib.load(model_path / 'feature_columns.pkl')
        
        logger.info(f"Model loaded from {model_path}")
