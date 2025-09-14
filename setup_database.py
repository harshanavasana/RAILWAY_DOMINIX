#!/usr/bin/env python3
"""
Database Setup Script for DominiX AI Train Control System
Creates all required tables and initial data for the system
"""
import os
import sys
import logging
from pathlib import Path
from sqlalchemy import create_engine, text, MetaData
from sqlalchemy.exc import SQLAlchemyError

# Add src to path
sys.path.append(str(Path(__file__).parent / 'src'))

from utils.config import load_config, get_database_url

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def create_database_schemas():
    """Create all required database schemas and tables"""
    
    config = load_config()
    db_url = get_database_url()
    
    try:
        # Create database engine
        engine = create_engine(db_url)
        
        logger.info("Connecting to database...")
        
        with engine.connect() as conn:
            # Start transaction
            trans = conn.begin()
            
            try:
                # 1. Train Schedules Table
                logger.info("Creating train_schedules table...")
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS train_schedules (
                        train_number VARCHAR(10) PRIMARY KEY,
                        train_name VARCHAR(255) NOT NULL,
                        route_data JSONB NOT NULL,
                        days_operational VARCHAR(100),
                        train_type VARCHAR(50),
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                """))
                
                # 2. Train Movement Data Table
                logger.info("Creating train_movement_data table...")
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS train_movement_data (
                        id SERIAL PRIMARY KEY,
                        train_number VARCHAR(10) NOT NULL,
                        current_station VARCHAR(10),
                        current_speed FLOAT,
                        distance_traveled FLOAT,
                        total_distance FLOAT,
                        scheduled_arrival TIMESTAMP,
                        actual_arrival TIMESTAMP,
                        scheduled_departure TIMESTAMP,
                        actual_departure TIMESTAMP,
                        delay_minutes INTEGER DEFAULT 0,
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        location_lat FLOAT,
                        location_lng FLOAT,
                        weather_condition VARCHAR(50),
                        track_condition VARCHAR(50)
                    );
                """))
                
                # 3. Conflicts Table
                logger.info("Creating conflicts table...")
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS conflicts (
                        id SERIAL PRIMARY KEY,
                        train1_id VARCHAR(10) NOT NULL,
                        train2_id VARCHAR(10) NOT NULL,
                        segment_id VARCHAR(50) NOT NULL,
                        conflict_type VARCHAR(20) NOT NULL,
                        severity VARCHAR(10) NOT NULL,
                        predicted_time TIMESTAMP,
                        resolution_suggested TEXT,
                        status VARCHAR(20) DEFAULT 'active',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        resolved_at TIMESTAMP,
                        resolved_by VARCHAR(100)
                    );
                """))
                
                # 4. Signal Detections Table
                logger.info("Creating signal_detections table...")
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS signal_detections (
                        id SERIAL PRIMARY KEY,
                        signal_id VARCHAR(50) NOT NULL,
                        predicted_class VARCHAR(50) NOT NULL,
                        confidence FLOAT NOT NULL,
                        description TEXT,
                        location_lat FLOAT,
                        location_lng FLOAT,
                        image_path VARCHAR(500),
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        processing_time_ms FLOAT
                    );
                """))
                
                # 5. Track Segments Table
                logger.info("Creating track_segments table...")
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS track_segments (
                        segment_id VARCHAR(50) PRIMARY KEY,
                        segment_name VARCHAR(255) NOT NULL,
                        start_station VARCHAR(10) NOT NULL,
                        end_station VARCHAR(10) NOT NULL,
                        length_km FLOAT NOT NULL,
                        max_speed_kmh FLOAT NOT NULL,
                        capacity INTEGER NOT NULL,
                        current_occupancy INTEGER DEFAULT 0,
                        status VARCHAR(20) DEFAULT 'operational',
                        maintenance_slots JSONB,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                """))
                
                # 6. ETA Predictions Table
                logger.info("Creating eta_predictions table...")
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS eta_predictions (
                        id SERIAL PRIMARY KEY,
                        train_number VARCHAR(10) NOT NULL,
                        station_code VARCHAR(10) NOT NULL,
                        predicted_eta TIMESTAMP NOT NULL,
                        confidence FLOAT NOT NULL,
                        delay_risk VARCHAR(10) NOT NULL,
                        factors JSONB,
                        model_version VARCHAR(50),
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                """))
                
                # 7. System Logs Table
                logger.info("Creating system_logs table...")
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS system_logs (
                        id SERIAL PRIMARY KEY,
                        service_name VARCHAR(50) NOT NULL,
                        log_level VARCHAR(10) NOT NULL,
                        message TEXT NOT NULL,
                        details JSONB,
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                """))
                
                # 8. Performance Metrics Table
                logger.info("Creating performance_metrics table...")
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS performance_metrics (
                        id SERIAL PRIMARY KEY,
                        metric_name VARCHAR(100) NOT NULL,
                        metric_value FLOAT NOT NULL,
                        metric_unit VARCHAR(20),
                        service_name VARCHAR(50),
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                """))
                
                # Create indexes for better performance
                logger.info("Creating database indexes...")
                
                indexes = [
                    "CREATE INDEX IF NOT EXISTS idx_train_movement_train_number ON train_movement_data(train_number);",
                    "CREATE INDEX IF NOT EXISTS idx_train_movement_timestamp ON train_movement_data(timestamp);",
                    "CREATE INDEX IF NOT EXISTS idx_conflicts_severity ON conflicts(severity);",
                    "CREATE INDEX IF NOT EXISTS idx_conflicts_status ON conflicts(status);",
                    "CREATE INDEX IF NOT EXISTS idx_signal_detections_signal_id ON signal_detections(signal_id);",
                    "CREATE INDEX IF NOT EXISTS idx_signal_detections_timestamp ON signal_detections(timestamp);",
                    "CREATE INDEX IF NOT EXISTS idx_eta_predictions_train_number ON eta_predictions(train_number);",
                    "CREATE INDEX IF NOT EXISTS idx_eta_predictions_timestamp ON eta_predictions(timestamp);",
                    "CREATE INDEX IF NOT EXISTS idx_system_logs_timestamp ON system_logs(timestamp);",
                    "CREATE INDEX IF NOT EXISTS idx_performance_metrics_timestamp ON performance_metrics(timestamp);"
                ]
                
                for index_sql in indexes:
                    conn.execute(text(index_sql))
                
                # Commit transaction
                trans.commit()
                logger.info("✅ Database schemas created successfully!")
                
            except Exception as e:
                trans.rollback()
                raise e
                
    except SQLAlchemyError as e:
        logger.error(f"Database error: {e}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        return False
    
    return True

def insert_sample_data():
    """Insert sample data for testing and development"""
    
    config = load_config()
    db_url = get_database_url()
    
    try:
        engine = create_engine(db_url)
        
        logger.info("Inserting sample data...")
        
        with engine.connect() as conn:
            trans = conn.begin()
            
            try:
                # Sample track segments
                logger.info("Inserting sample track segments...")
                conn.execute(text("""
                    INSERT INTO track_segments (segment_id, segment_name, start_station, end_station, length_km, max_speed_kmh, capacity)
                    VALUES 
                        ('NDLS_GGN_001', 'New Delhi - Gurgaon', 'NDLS', 'GGN', 25.5, 120, 4),
                        ('GGN_RE_001', 'Gurgaon - Rewari', 'GGN', 'RE', 45.2, 100, 3),
                        ('RE_JMKT_001', 'Rewari - Jhajjar', 'RE', 'JMKT', 30.8, 80, 2),
                        ('JMKT_ROHTAK_001', 'Jhajjar - Rohtak', 'JMKT', 'ROHTAK', 35.1, 90, 3),
                        ('ROHTAK_BHIWANI_001', 'Rohtak - Bhiwani', 'ROHTAK', 'BHIWANI', 55.3, 100, 2)
                    ON CONFLICT (segment_id) DO NOTHING;
                """))
                
                # Sample train schedules
                logger.info("Inserting sample train schedules...")
                conn.execute(text("""
                    INSERT INTO train_schedules (train_number, train_name, route_data, days_operational, train_type)
                    VALUES 
                        ('12345', 'Delhi - Bhiwani Express', 
                         '[{"station_code": "NDLS", "station_name": "New Delhi", "arrival_time": "06:00", "departure_time": "06:15", "distance": 0},
                           {"station_code": "GGN", "station_name": "Gurgaon", "arrival_time": "06:45", "departure_time": "06:47", "distance": 25.5},
                           {"station_code": "RE", "station_name": "Rewari", "arrival_time": "07:35", "departure_time": "07:37", "distance": 70.7},
                           {"station_code": "JMKT", "station_name": "Jhajjar", "arrival_time": "08:15", "departure_time": "08:17", "distance": 101.5},
                           {"station_code": "ROHTAK", "station_name": "Rohtak", "arrival_time": "09:00", "departure_time": "09:02", "distance": 136.6},
                           {"station_code": "BHIWANI", "station_name": "Bhiwani", "arrival_time": "10:30", "departure_time": "10:30", "distance": 191.9}]'::jsonb,
                         'Daily', 'Express'),
                        ('12346', 'Delhi - Rohtak Passenger', 
                         '[{"station_code": "NDLS", "station_name": "New Delhi", "arrival_time": "08:00", "departure_time": "08:15", "distance": 0},
                           {"station_code": "GGN", "station_name": "Gurgaon", "arrival_time": "08:45", "departure_time": "08:47", "distance": 25.5},
                           {"station_code": "RE", "station_name": "Rewari", "arrival_time": "09:35", "departure_time": "09:37", "distance": 70.7},
                           {"station_code": "JMKT", "station_name": "Jhajjar", "arrival_time": "10:15", "departure_time": "10:17", "distance": 101.5},
                           {"station_code": "ROHTAK", "station_name": "Rohtak", "arrival_time": "11:00", "departure_time": "11:00", "distance": 136.6}]'::jsonb,
                         'Daily', 'Passenger')
                    ON CONFLICT (train_number) DO NOTHING;
                """))
                
                # Sample performance metrics
                logger.info("Inserting sample performance metrics...")
                conn.execute(text("""
                    INSERT INTO performance_metrics (metric_name, metric_value, metric_unit, service_name)
                    VALUES 
                        ('system_uptime', 99.8, 'percent', 'system'),
                        ('eta_prediction_accuracy', 85.5, 'percent', 'eta_service'),
                        ('signal_detection_accuracy', 92.3, 'percent', 'signal_service'),
                        ('average_response_time', 150, 'ms', 'api_gateway'),
                        ('throughput_per_hour', 45, 'trains', 'optimizer_service')
                    ON CONFLICT DO NOTHING;
                """))
                
                trans.commit()
                logger.info("✅ Sample data inserted successfully!")
                
            except Exception as e:
                trans.rollback()
                raise e
                
    except Exception as e:
        logger.error(f"Error inserting sample data: {e}")
        return False
    
    return True

def verify_database_setup():
    """Verify that all tables were created correctly"""
    
    config = load_config()
    db_url = get_database_url()
    
    try:
        engine = create_engine(db_url)
        
        logger.info("Verifying database setup...")
        
        with engine.connect() as conn:
            # Get list of tables
            result = conn.execute(text("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public' 
                ORDER BY table_name;
            """))
            
            tables = [row[0] for row in result.fetchall()]
            
            expected_tables = [
                'train_schedules',
                'train_movement_data', 
                'conflicts',
                'signal_detections',
                'track_segments',
                'eta_predictions',
                'system_logs',
                'performance_metrics'
            ]
            
            logger.info("📊 Database Tables Created:")
            for table in expected_tables:
                if table in tables:
                    logger.info(f"  ✅ {table}")
                else:
                    logger.error(f"  ❌ {table} - MISSING!")
            
            # Check table counts
            logger.info("\n📈 Table Record Counts:")
            for table in tables:
                if table in expected_tables:
                    count_result = conn.execute(text(f"SELECT COUNT(*) FROM {table};"))
                    count = count_result.fetchone()[0]
                    logger.info(f"  {table}: {count} records")
            
            return all(table in tables for table in expected_tables)
            
    except Exception as e:
        logger.error(f"Error verifying database: {e}")
        return False

def main():
    """Main setup function"""
    logger.info("🚂 Setting up DominiX AI Train Control Database...")
    
    # Create schemas
    if not create_database_schemas():
        logger.error("❌ Failed to create database schemas")
        sys.exit(1)
    
    # Insert sample data
    if not insert_sample_data():
        logger.error("❌ Failed to insert sample data")
        sys.exit(1)
    
    # Verify setup
    if not verify_database_setup():
        logger.error("❌ Database verification failed")
        sys.exit(1)
    
    logger.info("🎉 Database setup completed successfully!")
    logger.info("\n📋 Next Steps:")
    logger.info("1. Start infrastructure services: docker-compose up -d")
    logger.info("2. Train AI models: python -m src.models.eta_prediction.train_eta")
    logger.info("3. Start services: python src/main.py")
    logger.info("4. Access dashboard: http://localhost:3000")

if __name__ == "__main__":
    main()
