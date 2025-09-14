# 🚂 DominiX AI Train Control System - Next Steps Guide

## 🎉 **Congratulations! Your DominiX System is Ready!**

You've successfully set up the foundation of your AI-powered train traffic control system. Here's your complete roadmap to get it fully operational.

## 📋 **Immediate Next Steps (Today)**

### 1. **🚀 Start Your System**
```bash
# Make the startup script executable
chmod +x start_system.py

# Start the complete system
python start_system.py
```

This will:
- ✅ Check all prerequisites
- ✅ Start Docker infrastructure (PostgreSQL, Redis, Kafka)
- ✅ Setup database schemas
- ✅ Initialize all services
- ✅ Prepare the dashboard

### 2. **🔧 Verify System Health**
```bash
# Check if all services are running
docker-compose ps

# View service logs
docker-compose logs -f

# Test API endpoints
curl http://localhost:8000/health  # ETA Service
curl http://localhost:8002/health  # Signal Service
curl http://localhost:8003/health  # Optimizer Service
```

### 3. **🎨 Launch Dashboard**
```bash
# Navigate to dashboard directory
cd src/dashboard

# Install dependencies (if not already done)
npm install

# Start the dashboard
npm start
```

Access your dashboard at: **http://localhost:3000**

## 🤖 **Phase 1: Train Your AI Models (Week 1)**

### **Step 1: Prepare Signal Detection Data**
```bash
# Create signal image directories
mkdir -p data/raw/signal_images/{red,yellow,green,double_yellow,red_yellow,flashing_yellow,flashing_green,off}

# Download or collect signal images for each class:
# - Red signals (stop)
# - Yellow signals (caution)
# - Green signals (proceed)
# - Double yellow signals
# - Red-yellow combinations
# - Flashing signals
# - Signal off/dark states
```

### **Step 2: Train Signal Detection Model**
```bash
# Train the signal detection model
python -m src.models.signal_frsign.train_signal

# Expected output:
# - Training accuracy: 85%+
# - Model saved to: ./models/checkpoints/signal_model/
# - Training plots and confusion matrix
```

### **Step 3: Prepare ETA Training Data**
```bash
# Create sample train movement data
python -c "
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# Generate sample data for ETA training
data = []
for i in range(1000):
    data.append({
        'train_number': f'1234{i%10}',
        'current_speed': np.random.uniform(20, 120),
        'distance_traveled': np.random.uniform(0, 500),
        'total_distance': 500,
        'eta_minutes': np.random.uniform(30, 300),
        'timestamp': datetime.now() - timedelta(hours=np.random.randint(0, 24))
    })

df = pd.DataFrame(data)
df.to_csv('data/raw/train_movement_data.csv', index=False)
print('Sample ETA training data created!')
"
```

### **Step 4: Train ETA Prediction Model**
```bash
# Train the ETA prediction model
python -m src.models.eta_prediction.train_eta

# Expected output:
# - LSTM model trained on train movement data
# - Model saved to: ./models/checkpoints/eta_model/
# - Performance metrics and validation results
```

## 🔌 **Phase 2: Real Data Integration (Week 2)**

### **Step 1: Connect to Indian Railway APIs**
Your API keys are already configured in `env_template.txt`. Now connect to real data:

```python
# Test your Indian Railway API connection
python -c "
import asyncio
from src.data_pipeline.timetable_ingest import IndianRailwayDataIngester
from src.utils.config import load_config

async def test_api():
    config = load_config()
    ingester = IndianRailwayDataIngester(config.__dict__)
    
    # Test live train status
    result = await ingester.fetch_live_train_status('12345', '15-01-2024')
    print('API Test Result:', result)

asyncio.run(test_api())
"
```

### **Step 2: Start Real-time Data Ingestion**
```bash
# Start continuous data monitoring
python -c "
import asyncio
from src.data_pipeline.timetable_ingest import IndianRailwayDataIngester
from src.utils.config import load_config

async def start_monitoring():
    config = load_config()
    ingester = IndianRailwayDataIngester(config.__dict__)
    
    # Monitor key trains
    train_numbers = ['12345', '12346', '12347', '12348', '12349']
    await ingester.continuous_monitoring(train_numbers)

# Run in background
asyncio.run(start_monitoring())
"
```

### **Step 3: Test ETA Predictions**
```bash
# Test ETA prediction with real data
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

### **Step 4: Test Signal Detection**
```bash
# Upload a signal image for testing
curl -X POST "http://localhost:8002/upload-signal-image" \
  -F "file=@path/to/signal/image.jpg" \
  -F "signal_id=test_signal_001" \
  -F "location_lat=28.6139" \
  -F "location_lng=77.2090"
```

## 🎯 **Phase 3: Optimization & Testing (Week 3)**

### **Step 1: Test MILP Optimization**
```python
# Test the optimization engine
python -c "
from src.models.optimizer.milp_scheduler import MILPScheduler, Train, TrackSegment, TrainType, Priority
from datetime import datetime, timedelta

# Create test scenario
scheduler = MILPScheduler({'time_horizon_hours': 24})

# Add track segments
segment1 = TrackSegment('seg1', 25.5, 120, 4)
segment2 = TrackSegment('seg2', 45.2, 100, 3)
scheduler.add_segment(segment1)
scheduler.add_segment(segment2)

# Add trains
train1 = Train('12345', TrainType.EXPRESS, Priority.HIGH, 'NDLS', 'BHIWANI', 
               datetime.now(), datetime.now() + timedelta(hours=4), 0, 60, 120, 200, 500, ['seg1', 'seg2'])
train2 = Train('12346', TrainType.PASSENGER, Priority.NORMAL, 'NDLS', 'ROHTAK',
               datetime.now() + timedelta(minutes=30), datetime.now() + timedelta(hours=3), 0, 45, 80, 150, 300, ['seg1'])

scheduler.add_train(train1)
scheduler.add_train(train2)

# Solve optimization
solution = scheduler.solve()
print('Optimization Result:', solution)
"
```

### **Step 2: Performance Testing**
```bash
# Run load tests on your APIs
python -c "
import requests
import time
import concurrent.futures

def test_eta_api():
    url = 'http://localhost:8000/predict-eta'
    data = {
        'train_number': '12345',
        'current_station': 'NDLS',
        'current_speed': 60.0,
        'distance_traveled': 150.0,
        'total_distance': 500.0,
        'timestamp': '2024-01-15T10:30:00'
    }
    
    start_time = time.time()
    response = requests.post(url, json=data)
    end_time = time.time()
    
    return {
        'status_code': response.status_code,
        'response_time': end_time - start_time,
        'success': response.status_code == 200
    }

# Run concurrent tests
with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
    futures = [executor.submit(test_eta_api) for _ in range(50)]
    results = [future.result() for future in futures]

success_rate = sum(1 for r in results if r['success']) / len(results)
avg_response_time = sum(r['response_time'] for r in results) / len(results)

print(f'Success Rate: {success_rate:.2%}')
print(f'Average Response Time: {avg_response_time:.3f}s')
"
```

### **Step 3: Dashboard Customization**
```bash
# Customize your dashboard
cd src/dashboard/src

# Edit App.js to add your specific features:
# - Custom KPIs for your railway network
# - Specific alert thresholds
# - Regional filters for your area
# - Custom color schemes
```

## 🚀 **Phase 4: Production Deployment (Week 4)**

### **Step 1: Production Configuration**
```bash
# Create production environment file
cp env_template.txt .env.production

# Update with production values:
# - Production database credentials
# - Production Redis configuration
# - Production API keys
# - Logging levels set to WARNING
# - Security configurations
```

### **Step 2: Docker Production Setup**
```bash
# Create production Docker Compose
cat > docker-compose.prod.yml << EOF
version: '3.8'
services:
  postgres:
    image: postgres:13
    environment:
      POSTGRES_DB: dominix_prod
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    ports:
      - "5432:5432"

  redis:
    image: redis:6-alpine
    volumes:
      - redis_data:/data
    ports:
      - "6379:6379"

  # Add your production services here
volumes:
  postgres_data:
  redis_data:
EOF
```

### **Step 3: Monitoring Setup**
```bash
# Install monitoring tools
pip install prometheus-client

# Add monitoring to your services
python -c "
from prometheus_client import start_http_server, Counter, Histogram
import time

# Metrics
request_count = Counter('http_requests_total', 'Total HTTP requests')
request_duration = Histogram('http_request_duration_seconds', 'HTTP request duration')

# Start monitoring server
start_http_server(8000)
print('Monitoring server started on port 8000')
"
```

## 📊 **Success Metrics & KPIs**

### **Technical Performance**
- ✅ ETA Prediction Accuracy: Target 85%+ within 5-minute window
- ✅ Signal Detection Accuracy: Target 90%+ for all signal types
- ✅ API Response Time: <100ms for 95% of requests
- ✅ System Uptime: 99.9% availability
- ✅ Throughput: Handle 1000+ trains per hour

### **Operational Impact**
- 🎯 Delay Reduction: 15-25% improvement in on-time performance
- 🎯 Throughput Increase: 20-30% more trains per section
- 🎯 Conflict Resolution: 95%+ of conflicts detected proactively
- 🎯 Resource Utilization: 10-15% improvement in track usage

## 🛠️ **Troubleshooting Guide**

### **Common Issues & Solutions**

#### **Issue: Docker services won't start**
```bash
# Solution: Check Docker status
docker system prune -f
docker-compose down
docker-compose up -d
```

#### **Issue: Database connection failed**
```bash
# Solution: Check database logs
docker-compose logs database
# Verify credentials in .env file
```

#### **Issue: API services not responding**
```bash
# Solution: Check service logs
docker-compose logs eta_service
# Restart specific service
docker-compose restart eta_service
```

#### **Issue: Dashboard not loading**
```bash
# Solution: Check Node.js and npm
cd src/dashboard
npm install
npm start
# Check browser console for errors
```

## 📞 **Support & Resources**

### **Documentation**
- 📖 **API Documentation**: http://localhost:8000/docs (when services are running)
- 📖 **Model Documentation**: See individual model files in `src/models/`
- 📖 **Dashboard Guide**: See `src/dashboard/README.md`

### **Development Tools**
```bash
# Code quality checks
black src/                    # Format code
flake8 src/                   # Lint code
mypy src/                     # Type checking

# Testing
pytest tests/                 # Run all tests
pytest --cov=src tests/       # Run with coverage
```

### **Monitoring Commands**
```bash
# System health
docker-compose ps             # Service status
docker stats                  # Resource usage
docker-compose logs -f        # Live logs

# Database queries
psql -h localhost -U user -d train_control
SELECT * FROM train_schedules LIMIT 5;
```

## 🎉 **You're All Set!**

Your DominiX AI Train Control System is now ready for:

1. ✅ **Real-time train monitoring**
2. ✅ **AI-powered ETA predictions**
3. ✅ **Automated signal detection**
4. ✅ **Intelligent scheduling optimization**
5. ✅ **Comprehensive dashboard monitoring**

### **Final Checklist**
- [ ] All services running and healthy
- [ ] AI models trained and loaded
- [ ] Real data flowing through the system
- [ ] Dashboard displaying live information
- [ ] APIs responding within performance targets
- [ ] Monitoring and alerting configured

**🚂 Welcome to the future of intelligent railway traffic control!**

---

*For additional support or questions, refer to the documentation in each component directory or check the project README files.*
