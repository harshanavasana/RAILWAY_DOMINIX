"""
Indian Railway timetable and real-time data ingestion pipeline
"""
import pandas as pd
import numpy as np
import requests
import json
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
import asyncio
import aiohttp
from kafka import KafkaProducer
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
import os
from pathlib import Path

logger = logging.getLogger(__name__)

class IndianRailwayDataIngester:
    """
    Data ingestion system for Indian Railway data from various sources
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        
        # API endpoints (these would be actual Indian Railway APIs)
        self.api_endpoints = {
            'live_train_status': 'https://api.railwayapi.com/v2/live/train/{train_number}/date/{date}',
            'pnr_status': 'https://api.railwayapi.com/v2/pnr-status/pnr/{pnr}/apikey/{api_key}',
            'train_schedule': 'https://api.railwayapi.com/v2/route/train/{train_number}/apikey/{api_key}',
            'station_code': 'https://api.railwayapi.com/v2/name-to-code/station/{station_name}/apikey/{api_key}',
            'train_between_stations': 'https://api.railwayapi.com/v2/between/source/{source}/dest/{dest}/date/{date}/apikey/{api_key}',
            'seat_availability': 'https://api.railwayapi.com/v2/check-seat/train/{train_number}/source/{source}/dest/{dest}/date/{date}/class/{class_code}/quota/{quota}/apikey/{api_key}',
            'fare_enquiry': 'https://api.railwayapi.com/v2/fare/train/{train_number}/source/{source}/dest/{dest}/age/{age}/pref/{pref}/quota/{quota}/date/{date}/apikey/{api_key}',
            'cancelled_trains': 'https://api.railwayapi.com/v2/cancelled/date/{date}/apikey/{api_key}',
            'rescheduled_trains': 'https://api.railwayapi.com/v2/rescheduled/date/{date}/apikey/{api_key}'
        }
        
        # Initialize connections
        self._setup_kafka_producer()
        self._setup_redis_connection()
        self._setup_database_connection()
        
        # Data schemas
        self.schemas = self._load_data_schemas()
        
    def _setup_kafka_producer(self):
        """Setup Kafka producer for streaming data"""
        try:
            self.kafka_producer = KafkaProducer(
                bootstrap_servers=self.config['kafka_bootstrap_servers'],
                value_serializer=lambda v: json.dumps(v).encode('utf-8'),
                key_serializer=lambda k: k.encode('utf-8') if k else None,
                retries=3,
                retry_backoff_ms=1000
            )
            logger.info("Kafka producer initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize Kafka producer: {e}")
            self.kafka_producer = None
    
    def _setup_redis_connection(self):
        """Setup Redis connection for caching"""
        try:
            self.redis_client = redis.Redis(
                host=self.config['redis_host'],
                port=self.config['redis_port'],
                password=self.config.get('redis_password'),
                decode_responses=True
            )
            logger.info("Redis connection established")
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            self.redis_client = None
    
    def _setup_database_connection(self):
        """Setup PostgreSQL database connection"""
        try:
            self.db_engine = create_engine(
                f"postgresql://{self.config['postgres_user']}:{self.config['postgres_password']}@{self.config['postgres_host']}:{self.config['postgres_port']}/{self.config['postgres_db']}"
            )
            logger.info("Database connection established")
        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            self.db_engine = None
    
    def _load_data_schemas(self) -> Dict[str, Any]:
        """Load data schemas for validation"""
        schema_path = Path(self.config.get('schema_path', './data/schema'))
        
        schemas = {}
        if schema_path.exists():
            for schema_file in schema_path.glob('*.json'):
                with open(schema_file, 'r') as f:
                    schemas[schema_file.stem] = json.load(f)
        
        return schemas
    
    async def fetch_live_train_status(self, train_number: str, date: str) -> Dict[str, Any]:
        """
        Fetch live train status from Indian Railway API
        
        Args:
            train_number: Train number (e.g., '12345')
            date: Date in DD-MM-YYYY format
            
        Returns:
            Live train status data
        """
        try:
            api_key = self.config['indian_railway_api_key']
            url = self.api_endpoints['live_train_status'].format(
                train_number=train_number, date=date
            )
            
            headers = {'Authorization': f'Bearer {api_key}'}
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers) as response:
                    if response.status == 200:
                        data = await response.json()
                        
                        # Process and clean the data
                        processed_data = self._process_train_status_data(data)
                        
                        # Cache in Redis
                        cache_key = f"train_status:{train_number}:{date}"
                        if self.redis_client:
                            self.redis_client.setex(
                                cache_key, 300, json.dumps(processed_data)  # 5 minute cache
                            )
                        
                        # Send to Kafka
                        self._send_to_kafka('train_status', processed_data, train_number)
                        
                        return processed_data
                    else:
                        logger.error(f"API request failed with status {response.status}")
                        return {}
                        
        except Exception as e:
            logger.error(f"Error fetching live train status: {e}")
            return {}
    
    def _process_train_status_data(self, raw_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process raw train status data"""
        processed = {
            'train_number': raw_data.get('train', {}).get('number'),
            'train_name': raw_data.get('train', {}).get('name'),
            'current_station': raw_data.get('current_station', {}).get('name'),
            'current_station_code': raw_data.get('current_station', {}).get('code'),
            'status': raw_data.get('position'),
            'last_updated': datetime.now().isoformat(),
            'route': []
        }
        
        # Process route information
        for station in raw_data.get('route', []):
            station_info = {
                'station_name': station.get('station', {}).get('name'),
                'station_code': station.get('station', {}).get('code'),
                'scheduled_arrival': station.get('scharr'),
                'scheduled_departure': station.get('schdep'),
                'actual_arrival': station.get('actarr'),
                'actual_departure': station.get('actdep'),
                'delay': station.get('delay'),
                'day': station.get('day'),
                'distance': station.get('distance'),
                'halt_time': station.get('halt')
            }
            processed['route'].append(station_info)
        
        return processed
    
    async def fetch_train_schedule(self, train_number: str) -> Dict[str, Any]:
        """
        Fetch complete train schedule/route information
        
        Args:
            train_number: Train number
            
        Returns:
            Train schedule data
        """
        try:
            api_key = self.config['indian_railway_api_key']
            url = self.api_endpoints['train_schedule'].format(
                train_number=train_number, api_key=api_key
            )
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        processed_data = self._process_schedule_data(data)
                        
                        # Store in database
                        self._store_schedule_in_db(processed_data)
                        
                        return processed_data
                    else:
                        logger.error(f"Schedule API request failed with status {response.status}")
                        return {}
                        
        except Exception as e:
            logger.error(f"Error fetching train schedule: {e}")
            return {}
    
    def _process_schedule_data(self, raw_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process raw schedule data"""
        processed = {
            'train_number': raw_data.get('train', {}).get('number'),
            'train_name': raw_data.get('train', {}).get('name'),
            'days': raw_data.get('train', {}).get('days'),
            'classes': raw_data.get('train', {}).get('classes'),
            'route': []
        }
        
        # Process route information
        for station in raw_data.get('route', []):
            station_info = {
                'station_name': station.get('station', {}).get('name'),
                'station_code': station.get('station', {}).get('code'),
                'arrival_time': station.get('scharr'),
                'departure_time': station.get('schdep'),
                'day': station.get('day'),
                'distance': station.get('distance'),
                'halt_time': station.get('halt')
            }
            processed['route'].append(station_info)
        
        return processed
    
    async def fetch_trains_between_stations(self, source: str, dest: str, date: str) -> List[Dict[str, Any]]:
        """
        Fetch trains between two stations
        
        Args:
            source: Source station code
            dest: Destination station code
            date: Journey date
            
        Returns:
            List of available trains
        """
        try:
            api_key = self.config['indian_railway_api_key']
            url = self.api_endpoints['train_between_stations'].format(
                source=source, dest=dest, date=date, api_key=api_key
            )
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        processed_data = self._process_trains_between_stations(data)
                        
                        return processed_data
                    else:
                        logger.error(f"Trains between stations API failed with status {response.status}")
                        return []
                        
        except Exception as e:
            logger.error(f"Error fetching trains between stations: {e}")
            return []
    
    def _process_trains_between_stations(self, raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Process trains between stations data"""
        trains = []
        
        for train in raw_data.get('trains', []):
            train_info = {
                'train_number': train.get('number'),
                'train_name': train.get('name'),
                'source': train.get('from', {}).get('code'),
                'destination': train.get('to', {}).get('code'),
                'departure_time': train.get('src_departure_time'),
                'arrival_time': train.get('dest_arrival_time'),
                'travel_time': train.get('travel_time'),
                'days': train.get('days')
            }
            trains.append(train_info)
        
        return trains
    
    async def fetch_cancelled_trains(self, date: str) -> List[Dict[str, Any]]:
        """Fetch list of cancelled trains for a date"""
        try:
            api_key = self.config['indian_railway_api_key']
            url = self.api_endpoints['cancelled_trains'].format(
                date=date, api_key=api_key
            )
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        return data.get('trains', [])
                    else:
                        logger.error(f"Cancelled trains API failed with status {response.status}")
                        return []
                        
        except Exception as e:
            logger.error(f"Error fetching cancelled trains: {e}")
            return []
    
    async def fetch_rescheduled_trains(self, date: str) -> List[Dict[str, Any]]:
        """Fetch list of rescheduled trains for a date"""
        try:
            api_key = self.config['indian_railway_api_key']
            url = self.api_endpoints['rescheduled_trains'].format(
                date=date, api_key=api_key
            )
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        return data.get('trains', [])
                    else:
                        logger.error(f"Rescheduled trains API failed with status {response.status}")
                        return []
                        
        except Exception as e:
            logger.error(f"Error fetching rescheduled trains: {e}")
            return []
    
    def _send_to_kafka(self, topic: str, data: Dict[str, Any], key: str = None):
        """Send data to Kafka topic"""
        if self.kafka_producer:
            try:
                topic_name = f"{topic}_{self.config.get('kafka_topic_suffix', '')}"
                self.kafka_producer.send(topic_name, value=data, key=key)
                self.kafka_producer.flush()
                logger.debug(f"Sent data to Kafka topic: {topic_name}")
            except Exception as e:
                logger.error(f"Error sending to Kafka: {e}")
    
    def _store_schedule_in_db(self, schedule_data: Dict[str, Any]):
        """Store train schedule in PostgreSQL database"""
        if not self.db_engine:
            return
        
        try:
            # Create train schedule table if not exists
            create_table_query = """
            CREATE TABLE IF NOT EXISTS train_schedules (
                train_number VARCHAR(10) PRIMARY KEY,
                train_name VARCHAR(255),
                route_data JSONB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
            
            with self.db_engine.connect() as conn:
                conn.execute(text(create_table_query))
                conn.commit()
            
            # Insert or update schedule data
            insert_query = """
            INSERT INTO train_schedules (train_number, train_name, route_data, updated_at)
            VALUES (:train_number, :train_name, :route_data, CURRENT_TIMESTAMP)
            ON CONFLICT (train_number) 
            DO UPDATE SET 
                train_name = EXCLUDED.train_name,
                route_data = EXCLUDED.route_data,
                updated_at = CURRENT_TIMESTAMP;
            """
            
            with self.db_engine.connect() as conn:
                conn.execute(text(insert_query), {
                    'train_number': schedule_data['train_number'],
                    'train_name': schedule_data['train_name'],
                    'route_data': json.dumps(schedule_data['route'])
                })
                conn.commit()
                
            logger.info(f"Stored schedule for train {schedule_data['train_number']}")
            
        except SQLAlchemyError as e:
            logger.error(f"Database error storing schedule: {e}")
    
    async def ingest_daily_data(self, date: str):
        """
        Ingest comprehensive daily data for all trains
        
        Args:
            date: Date in DD-MM-YYYY format
        """
        logger.info(f"Starting daily data ingestion for {date}")
        
        # Fetch cancelled and rescheduled trains
        cancelled_trains = await self.fetch_cancelled_trains(date)
        rescheduled_trains = await self.fetch_rescheduled_trains(date)
        
        # Process cancelled trains
        for train in cancelled_trains:
            cancellation_data = {
                'train_number': train.get('number'),
                'train_name': train.get('name'),
                'cancellation_type': 'cancelled',
                'date': date,
                'timestamp': datetime.now().isoformat()
            }
            self._send_to_kafka('train_cancellation', cancellation_data, train.get('number'))
        
        # Process rescheduled trains
        for train in rescheduled_trains:
            reschedule_data = {
                'train_number': train.get('number'),
                'train_name': train.get('name'),
                'cancellation_type': 'rescheduled',
                'rescheduled_time': train.get('rescheduled_time'),
                'date': date,
                'timestamp': datetime.now().isoformat()
            }
            self._send_to_kafka('train_reschedule', reschedule_data, train.get('number'))
        
        logger.info(f"Daily data ingestion completed for {date}")
    
    async def continuous_monitoring(self, train_numbers: List[str]):
        """
        Continuously monitor specific trains for real-time updates
        
        Args:
            train_numbers: List of train numbers to monitor
        """
        logger.info(f"Starting continuous monitoring for {len(train_numbers)} trains")
        
        while True:
            current_date = datetime.now().strftime('%d-%m-%Y')
            
            # Monitor each train
            tasks = []
            for train_number in train_numbers:
                task = self.fetch_live_train_status(train_number, current_date)
                tasks.append(task)
            
            # Execute all monitoring tasks concurrently
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Process results
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.error(f"Error monitoring train {train_numbers[i]}: {result}")
                elif result:
                    logger.debug(f"Updated status for train {train_numbers[i]}")
            
            # Wait before next monitoring cycle
            await asyncio.sleep(60)  # Monitor every minute
    
    def get_cached_data(self, key: str) -> Optional[Dict[str, Any]]:
        """Get data from Redis cache"""
        if self.redis_client:
            try:
                cached_data = self.redis_client.get(key)
                if cached_data:
                    return json.loads(cached_data)
            except Exception as e:
                logger.error(f"Error retrieving cached data: {e}")
        return None
    
    def cleanup_old_cache(self, max_age_hours: int = 24):
        """Clean up old cached data"""
        if not self.redis_client:
            return
        
        try:
            # Get all cache keys
            keys = self.redis_client.keys("train_*")
            current_time = datetime.now().timestamp()
            
            for key in keys:
                # Check key age (simplified approach)
                ttl = self.redis_client.ttl(key)
                if ttl == -1:  # No expiration set
                    self.redis_client.expire(key, max_age_hours * 3600)
                    
            logger.info(f"Cleaned up cache for {len(keys)} keys")
            
        except Exception as e:
            logger.error(f"Error cleaning up cache: {e}")
