"""
Configuration management for DominiX AI Train Control System
"""
import os
from typing import Dict, Any, List
from pydantic import BaseSettings, Field
from pathlib import Path
import logging

class Settings(BaseSettings):
    """Application settings with environment variable support"""
    
    # Indian Railway API Keys
    indian_railway_api_key: str = Field(default="", env="INDIAN_RAILWAY_API_KEY")
    railway_gps_api_key: str = Field(default="", env="RAILWAY_GPS_API_KEY")
    signaling_api_key: str = Field(default="", env="SIGNALING_API_KEY")
    
    # Kaggle Configuration
    kaggle_username: str = Field(default="harshavasana", env="KAGGLE_USERNAME")
    kaggle_key: str = Field(default="ffd8c8a7667c490d3e67845e14edaf38", env="KAGGLE_KEY")
    
    # Database Configuration
    postgres_host: str = Field(default="localhost", env="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, env="POSTGRES_PORT")
    postgres_db: str = Field(default="train_control", env="POSTGRES_DB")
    postgres_user: str = Field(default="user", env="POSTGRES_USER")
    postgres_password: str = Field(default="password", env="POSTGRES_PASSWORD")
    
    # Redis Configuration
    redis_host: str = Field(default="localhost", env="REDIS_HOST")
    redis_port: int = Field(default=6379, env="REDIS_PORT")
    redis_password: str = Field(default="", env="REDIS_PASSWORD")
    
    # Kafka Configuration
    kafka_bootstrap_servers: str = Field(default="localhost:9092", env="KAFKA_BOOTSTRAP_SERVERS")
    kafka_topic_train_data: str = Field(default="train_data", env="KAFKA_TOPIC_TRAIN_DATA")
    kafka_topic_signals: str = Field(default="signal_data", env="KAFKA_TOPIC_SIGNALS")
    kafka_topic_eta_predictions: str = Field(default="eta_predictions", env="KAFKA_TOPIC_ETA_PREDICTIONS")
    
    # ML Model Configuration
    model_eta_checkpoint_path: str = Field(default="./models/checkpoints/eta_model/", env="MODEL_ETA_CHECKPOINT_PATH")
    model_perception_checkpoint_path: str = Field(default="./models/checkpoints/perception_model/", env="MODEL_PERCEPTION_CHECKPOINT_PATH")
    model_signal_checkpoint_path: str = Field(default="./models/checkpoints/signal_model/", env="MODEL_SIGNAL_CHECKPOINT_PATH")
    
    # API Configuration
    api_host: str = Field(default="0.0.0.0", env="API_HOST")
    api_port: int = Field(default=8000, env="API_PORT")
    cors_origins: List[str] = Field(default=["http://localhost:3000", "http://localhost:3001"], env="CORS_ORIGINS")
    
    # Logging Configuration
    log_level: str = Field(default="INFO", env="LOG_LEVEL")
    log_file_path: str = Field(default="./logs/dominix.log", env="LOG_FILE_PATH")
    
    # Simulation Configuration
    simulation_mode: bool = Field(default=False, env="SIMULATION_MODE")
    digital_twin_enabled: bool = Field(default=True, env="DIGITAL_TWIN_ENABLED")
    
    # Performance Configuration
    max_concurrent_requests: int = Field(default=100, env="MAX_CONCURRENT_REQUESTS")
    request_timeout: int = Field(default=30, env="REQUEST_TIMEOUT")
    batch_size: int = Field(default=32, env="BATCH_SIZE")
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

# Global settings instance
settings = Settings()

def load_config() -> Settings:
    """Load application configuration"""
    return settings

def setup_logging():
    """Setup logging configuration"""
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)
    
    # Create logs directory if it doesn't exist
    log_path = Path(settings.log_file_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    
    logging.basicConfig(
        level=log_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(settings.log_file_path),
            logging.StreamHandler()
        ]
    )
    
    return logging.getLogger(__name__)

def get_database_url() -> str:
    """Get PostgreSQL database URL"""
    return f"postgresql://{settings.postgres_user}:{settings.postgres_password}@{settings.postgres_host}:{settings.postgres_port}/{settings.postgres_db}"

def get_redis_url() -> str:
    """Get Redis URL"""
    if settings.redis_password:
        return f"redis://:{settings.redis_password}@{settings.redis_host}:{settings.redis_port}"
    return f"redis://{settings.redis_host}:{settings.redis_port}"

def validate_api_keys() -> Dict[str, bool]:
    """Validate that required API keys are present"""
    validation_results = {
        "indian_railway_api": bool(settings.indian_railway_api_key),
        "railway_gps_api": bool(settings.railway_gps_api_key),
        "signaling_api": bool(settings.signaling_api_key),
        "kaggle_api": bool(settings.kaggle_key)
    }
    
    missing_keys = [key for key, present in validation_results.items() if not present]
    if missing_keys:
        logging.warning(f"Missing API keys: {missing_keys}")
    
    return validation_results
