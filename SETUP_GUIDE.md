# DominiX AI Train Control System - Setup Guide

## Overview
This guide will help you set up the DominiX AI-Powered Train Traffic Control System for SIH25022. The system provides real-time train scheduling optimization, ETA predictions, conflict detection, and a comprehensive dashboard for Indian Railways.

## Prerequisites

### System Requirements
- **OS**: Windows 10/11, macOS 10.15+, or Ubuntu 18.04+
- **RAM**: Minimum 8GB, Recommended 16GB+
- **Storage**: Minimum 10GB free space
- **Python**: 3.8 or higher
- **Node.js**: 16.x or higher (for dashboard)
- **Docker**: 20.x or higher
- **Docker Compose**: 2.x or higher

### Required API Keys
1. **Indian Railway API Key**: Get from Indian Railways API portal
2. **Kaggle API Key**: Already configured in `kaggle (1).json`
3. **GPS/Tracking API Key**: For real-time train location data
4. **Signaling API Key**: For signal status data

## Installation Steps

### 1. Clone and Setup Environment

```bash
# Clone the repository
git clone <repository-url>
cd DominiX-AI-Train-Control

# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

# Install Python dependencies
pip install -r requirements.txt
```

### 2. Configure Environment Variables

```bash
# Copy the environment template
cp env_template.txt .env

# Edit .env file with your actual API keys
# Windows:
notepad .env
# macOS/Linux:
nano .env
```

**Required Environment Variables:**
```env
# Indian Railway API Keys
INDIAN_RAILWAY_API_KEY=your_actual_api_key_here
RAILWAY_GPS_API_KEY=your_gps_api_key_here
SIGNALING_API_KEY=your_signaling_api_key_here

# Kaggle Configuration (already configured)
KAGGLE_USERNAME=harshavasana
KAGGLE_KEY=ffd8c8a7667c490d3e67845e14edaf38

# Database Configuration
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=train_control
POSTGRES_USER=user
POSTGRES_PASSWORD=password

# Redis Configuration
REDIS_HOST=localhost
REDIS_PORT=6379

# Kafka Configuration
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
```

### 3. Setup Infrastructure with Docker

```bash
# Start all infrastructure services
docker-compose up -d

# Verify services are running
docker-compose ps

# Check logs if needed
docker-compose logs kafka
docker-compose logs database
docker-compose logs redis
```

### 4. Database Setup

```bash
# Connect to PostgreSQL and create initial schema
psql -h localhost -U user -d train_control

# Run the following SQL commands:
CREATE TABLE IF NOT EXISTS train_schedules (
    train_number VARCHAR(10) PRIMARY KEY,
    train_name VARCHAR(255),
    route_data JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS train_movement_data (
    id SERIAL PRIMARY KEY,
    train_number VARCHAR(10),
    current_station VARCHAR(10),
    current_speed FLOAT,
    distance_traveled FLOAT,
    total_distance FLOAT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conflicts (
    id SERIAL PRIMARY KEY,
    train1_id VARCHAR(10),
    train2_id VARCHAR(10),
    segment_id VARCHAR(50),
    conflict_type VARCHAR(20),
    severity VARCHAR(10),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

# Exit psql
\q
```

### 5. Setup Kaggle API

```bash
# Install Kaggle CLI
pip install kaggle

# Setup Kaggle credentials (already configured)
mkdir -p ~/.kaggle
cp kaggle\ \(1\).json ~/.kaggle/kaggle.json
chmod 600 ~/.kaggle/kaggle.json

# Test Kaggle connection
kaggle datasets list
```

### 6. Download Sample Data

```bash
# Create data directories
mkdir -p data/raw data/processed data/synthetic

# Download sample railway datasets from Kaggle
# (Replace with actual railway datasets when available)
kaggle datasets download -d railway-data/indian-railway-trains
unzip indian-railway-trains.zip -d data/raw/

kaggle datasets download -d railway-data/train-schedules
unzip train-schedules.zip -d data/raw/
```

### 7. Setup Frontend Dashboard

```bash
# Navigate to dashboard directory
cd src/dashboard

# Install Node.js dependencies
npm install

# Install additional React dependencies
npm install @mui/material @emotion/react @emotion/styled
npm install @mui/icons-material
npm install react-chartjs-2 chart.js
npm install axios

# Build the dashboard
npm run build
```

### 8. Train Initial Models

```bash
# Navigate back to project root
cd ../..

# Run initial model training
python -m src.models.eta_prediction.train_eta

# Train signal detection model
python -m src.models.signal_frsign.train_signal

# Train object detection model
python -m src.models.perception_osdar.train_detector
```

### 9. Start the Services

```bash
# Start all services in the background
python src/main.py &

# Or start individual services:
# ETA Service
python src/services/eta_service.py &

# Optimizer Service
python src/services/optimizer_service.py &

# Perception Service
python src/services/perception_service.py &

# Signal Service
python src/services/signal_service.py &
```

### 10. Start the Dashboard

```bash
# Start React dashboard
cd src/dashboard
npm start
```

## Verification

### 1. Check Service Health

```bash
# Check ETA service
curl http://localhost:8000/health

# Check optimizer service
curl http://localhost:8003/health

# Check perception service
curl http://localhost:8001/health

# Check signal service
curl http://localhost:8002/health
```

### 2. Access Dashboard

Open your browser and navigate to:
- **Main Dashboard**: http://localhost:3000
- **API Documentation**: http://localhost:8000/docs

### 3. Test ETA Prediction

```bash
# Test ETA prediction API
curl -X POST "http://localhost:8000/predict-eta" \
  -H "Content-Type: application/json" \
  -d '{
    "train_number": "12345",
    "current_station": "NDLS",
    "current_speed": 60.0,
    "distance_traveled": 150.0,
    "total_distance": 500.0,
    "timestamp": "2024-01-15T10:30:00"
  }'
```

## Configuration Options

### Model Configuration

Edit `src/utils/config.py` to adjust:
- Model hyperparameters
- Training epochs
- Batch sizes
- Sequence lengths

### Dashboard Configuration

Edit `src/dashboard/src/App.js` to customize:
- Refresh intervals
- Chart types
- Alert thresholds
- UI themes

### Optimization Parameters

Edit `src/models/optimizer/milp_scheduler.py` to adjust:
- Time horizons
- Delay tolerances
- Priority weights
- Safety constraints

## Troubleshooting

### Common Issues

1. **Port Conflicts**
   ```bash
   # Check which ports are in use
   netstat -tulpn | grep :8000
   # Change ports in docker-compose.yml if needed
   ```

2. **Memory Issues**
   ```bash
   # Increase Docker memory limits
   # Edit docker-compose.yml and add:
   deploy:
     resources:
       limits:
         memory: 4G
   ```

3. **API Key Issues**
   ```bash
   # Verify API keys are correctly set
   python -c "from src.utils.config import validate_api_keys; print(validate_api_keys())"
   ```

4. **Database Connection Issues**
   ```bash
   # Test database connection
   python -c "from src.utils.config import get_database_url; print(get_database_url())"
   ```

### Logs and Monitoring

```bash
# View service logs
docker-compose logs -f eta_service
docker-compose logs -f optimizer_service

# Monitor system resources
docker stats

# Check application logs
tail -f logs/dominix.log
```

## Development Setup

### Running Tests

```bash
# Run all tests
pytest tests/

# Run specific test modules
pytest tests/test_eta.py
pytest tests/test_optimizer.py

# Run with coverage
pytest --cov=src tests/
```

### Code Quality

```bash
# Install development dependencies
pip install black flake8 mypy

# Format code
black src/

# Lint code
flake8 src/

# Type checking
mypy src/
```

### Adding New Features

1. **New AI Models**: Add to `src/models/`
2. **New Services**: Add to `src/services/`
3. **New APIs**: Add to FastAPI applications
4. **New Dashboard Components**: Add to `src/dashboard/src/components/`

## Production Deployment

### Docker Production Build

```bash
# Build production images
docker-compose -f docker-compose.prod.yml build

# Deploy to production
docker-compose -f docker-compose.prod.yml up -d
```

### Environment Variables for Production

```env
# Production settings
LOG_LEVEL=WARNING
SIMULATION_MODE=False
MAX_CONCURRENT_REQUESTS=1000
REQUEST_TIMEOUT=60

# Production database
POSTGRES_HOST=your-production-db-host
POSTGRES_DB=dominix_prod

# Production Redis
REDIS_HOST=your-production-redis-host
```

## Support and Documentation

- **API Documentation**: Available at `/docs` when services are running
- **Model Documentation**: See individual model files in `src/models/`
- **Dashboard Documentation**: See `src/dashboard/README.md`

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests for new functionality
5. Submit a pull request

## License

This project is licensed under the MIT License. See the LICENSE file for details.

---

**Note**: This is a comprehensive setup guide for the DominiX AI Train Control System. Make sure to replace placeholder API keys with actual ones before running in production.
