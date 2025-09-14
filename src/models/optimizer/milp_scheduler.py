"""
Mixed Integer Linear Programming (MILP) based train scheduling optimizer
for maximizing section throughput in Indian Railways
"""
import numpy as np
import pandas as pd
from ortools.linear_solver import pywraplp
from typing import Dict, List, Tuple, Any, Optional
import logging
from dataclasses import dataclass
from enum import Enum
import json
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

class TrainType(Enum):
    """Train type enumeration"""
    PASSENGER = "passenger"
    FREIGHT = "freight"
    EXPRESS = "express"
    MAIL = "mail"
    RAJDHANI = "rajdhani"
    SHATABDI = "shatabdi"

class Priority(Enum):
    """Train priority levels"""
    CRITICAL = 1  # Rajdhani, Shatabdi
    HIGH = 2      # Express, Mail
    NORMAL = 3    # Passenger
    LOW = 4       # Freight

@dataclass
class Train:
    """Train data structure"""
    train_id: str
    train_type: TrainType
    priority: Priority
    origin_station: str
    destination_station: str
    scheduled_departure: datetime
    scheduled_arrival: datetime
    current_position: float  # Distance from origin
    current_speed: float
    max_speed: float
    length: float  # Train length in meters
    weight: float  # Train weight in tons
    route_segments: List[str]  # List of track segments
    estimated_eta: Optional[datetime] = None

@dataclass
class TrackSegment:
    """Track segment data structure"""
    segment_id: str
    length: float  # Length in km
    max_speed: float  # Maximum allowed speed
    capacity: int  # Number of trains that can be on segment simultaneously
    current_occupancy: int = 0
    maintenance_slots: List[Tuple[datetime, datetime]] = None

@dataclass
class Conflict:
    """Conflict information"""
    train1_id: str
    train2_id: str
    segment_id: str
    conflict_time: datetime
    conflict_type: str  # 'overtaking', 'meeting', 'crossing'
    severity: str  # 'low', 'medium', 'high'

class MILPScheduler:
    """
    MILP-based train scheduling optimizer for conflict resolution
    and throughput maximization
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.solver = pywraplp.Solver.CreateSolver('SCIP')
        
        # Decision variables
        self.departure_vars = {}  # departure_time[train_id, station_id]
        self.arrival_vars = {}    # arrival_time[train_id, station_id]
        self.occupancy_vars = {}  # occupancy[train_id, segment_id, time]
        self.overtaking_vars = {} # overtaking[train1, train2, segment]
        
        # Data structures
        self.trains: Dict[str, Train] = {}
        self.segments: Dict[str, TrackSegment] = {}
        self.conflicts: List[Conflict] = []
        
        # Optimization parameters
        self.time_horizon = config.get('time_horizon_hours', 24)
        self.time_step = config.get('time_step_minutes', 5)
        self.max_delay = config.get('max_delay_minutes', 60)
        
    def add_train(self, train: Train):
        """Add train to the scheduling system"""
        self.trains[train.train_id] = train
        logger.info(f"Added train {train.train_id} of type {train.train_type.value}")
        
    def add_segment(self, segment: TrackSegment):
        """Add track segment to the system"""
        self.segments[segment.segment_id] = segment
        logger.info(f"Added segment {segment.segment_id} with capacity {segment.capacity}")
        
    def create_decision_variables(self):
        """Create MILP decision variables"""
        time_points = self._generate_time_points()
        
        # Departure and arrival time variables
        for train_id, train in self.trains.items():
            for segment_id in train.route_segments:
                # Continuous variables for departure and arrival times
                self.departure_vars[train_id, segment_id] = self.solver.NumVar(
                    0, self.solver.infinity(), f'dep_{train_id}_{segment_id}'
                )
                self.arrival_vars[train_id, segment_id] = self.solver.NumVar(
                    0, self.solver.infinity(), f'arr_{train_id}_{segment_id}'
                )
        
        # Binary variables for segment occupancy
        for train_id, train in self.trains.items():
            for segment_id in train.route_segments:
                for t in time_points:
                    self.occupancy_vars[train_id, segment_id, t] = self.solver.IntVar(
                        0, 1, f'occ_{train_id}_{segment_id}_{t}'
                    )
        
        # Binary variables for overtaking decisions
        train_pairs = [(t1, t2) for t1 in self.trains.keys() 
                      for t2 in self.trains.keys() if t1 != t2]
        
        for train1_id, train2_id in train_pairs:
            common_segments = set(train1.route_segments) & set(train2.route_segments)
            for segment_id in common_segments:
                self.overtaking_vars[train1_id, train2_id, segment_id] = self.solver.IntVar(
                    0, 1, f'overtake_{train1_id}_{train2_id}_{segment_id}'
                )
        
        logger.info(f"Created decision variables for {len(self.trains)} trains")
        
    def add_constraints(self):
        """Add MILP constraints"""
        self._add_sequence_constraints()
        self._add_capacity_constraints()
        self._add_safety_constraints()
        self._add_overtaking_constraints()
        self._add_priority_constraints()
        
    def _add_sequence_constraints(self):
        """Add constraints for train movement sequence"""
        for train_id, train in self.trains.items():
            segments = train.route_segments
            
            for i in range(len(segments) - 1):
                current_segment = segments[i]
                next_segment = segments[i + 1]
                
                # Arrival at current segment must be before departure from next segment
                self.solver.Add(
                    self.arrival_vars[train_id, current_segment] <= 
                    self.departure_vars[train_id, next_segment]
                )
                
                # Minimum travel time between segments
                segment_length = self.segments[current_segment].length
                min_travel_time = segment_length / train.max_speed * 60  # Convert to minutes
                
                self.solver.Add(
                    self.arrival_vars[train_id, current_segment] - 
                    self.departure_vars[train_id, current_segment] >= min_travel_time
                )
    
    def _add_capacity_constraints(self):
        """Add track capacity constraints"""
        time_points = self._generate_time_points()
        
        for segment_id, segment in self.segments.items():
            for t in time_points:
                # Sum of trains on segment at time t should not exceed capacity
                trains_on_segment = [
                    self.occupancy_vars[train_id, segment_id, t]
                    for train_id in self.trains.keys()
                    if segment_id in self.trains[train_id].route_segments
                ]
                
                if trains_on_segment:
                    self.solver.Add(
                        sum(trains_on_segment) <= segment.capacity
                    )
    
    def _add_safety_constraints(self):
        """Add safety constraints (minimum headway, no collisions)"""
        for segment_id, segment in self.segments.items():
            trains_on_segment = [
                train_id for train_id, train in self.trains.items()
                if segment_id in train.route_segments
            ]
            
            for i in range(len(trains_on_segment)):
                for j in range(i + 1, len(trains_on_segment)):
                    train1_id = trains_on_segment[i]
                    train2_id = trains_on_segment[j]
                    
                    # Minimum headway between trains
                    min_headway = 5  # 5 minutes minimum headway
                    
                    # Train 1 arrives before Train 2 departs OR Train 2 arrives before Train 1 departs
                    self.solver.Add(
                        self.arrival_vars[train1_id, segment_id] + min_headway <= 
                        self.departure_vars[train2_id, segment_id]
                    ).OnlyEnforceIf(
                        self.overtaking_vars[train1_id, train2_id, segment_id]
                    )
                    
                    self.solver.Add(
                        self.arrival_vars[train2_id, segment_id] + min_headway <= 
                        self.departure_vars[train1_id, segment_id]
                    ).OnlyEnforceIf(
                        self.overtaking_vars[train2_id, train1_id, segment_id]
                    )
    
    def _add_overtaking_constraints(self):
        """Add constraints for overtaking decisions"""
        for train1_id, train2_id, segment_id in self.overtaking_vars.keys():
            # Only one train can overtake the other
            self.solver.Add(
                self.overtaking_vars[train1_id, train2_id, segment_id] +
                self.overtaking_vars[train2_id, train1_id, segment_id] == 1
            )
    
    def _add_priority_constraints(self):
        """Add priority-based constraints"""
        for train1_id, train1 in self.trains.items():
            for train2_id, train2 in self.trains.items():
                if train1_id != train2_id and train1.priority.value < train2.priority.value:
                    # Higher priority train (lower value) should have preference
                    common_segments = set(train1.route_segments) & set(train2.route_segments)
                    
                    for segment_id in common_segments:
                        # Higher priority train should not be delayed by lower priority train
                        self.solver.Add(
                            self.arrival_vars[train1_id, segment_id] <= 
                            self.arrival_vars[train2_id, segment_id] + 30  # Allow 30 min buffer
                        )
    
    def set_objective(self):
        """Set optimization objective"""
        # Multi-objective optimization:
        # 1. Minimize total delay
        # 2. Maximize throughput
        # 3. Minimize conflicts
        
        objective_terms = []
        
        # Minimize total delay
        delay_penalty = 0
        for train_id, train in self.trains.items():
            final_segment = train.route_segments[-1]
            scheduled_arrival = train.scheduled_arrival.timestamp() / 60  # Convert to minutes
            
            delay_penalty += (self.arrival_vars[train_id, final_segment] - scheduled_arrival)
        
        objective_terms.append(delay_penalty * 10)  # High weight for delay minimization
        
        # Maximize throughput (minimize negative throughput)
        throughput_penalty = 0
        for segment_id, segment in self.segments.items():
            trains_count = sum(1 for train in self.trains.values() 
                             if segment_id in train.route_segments)
            throughput_penalty -= trains_count * 100
        
        objective_terms.append(throughput_penalty)
        
        # Minimize conflicts (overtaking penalties)
        conflict_penalty = 0
        for var in self.overtaking_vars.values():
            conflict_penalty += var * 50  # Penalty for overtaking
        
        objective_terms.append(conflict_penalty)
        
        # Set objective
        self.solver.Minimize(sum(objective_terms))
    
    def solve(self) -> Dict[str, Any]:
        """Solve the MILP optimization problem"""
        logger.info("Starting MILP optimization...")
        
        # Create variables and constraints
        self.create_decision_variables()
        self.add_constraints()
        self.set_objective()
        
        # Solve
        status = self.solver.Solve()
        
        if status == pywraplp.Solver.OPTIMAL:
            logger.info("Optimal solution found!")
            return self._extract_solution()
        elif status == pywraplp.Solver.FEASIBLE:
            logger.warning("Feasible solution found (not optimal)")
            return self._extract_solution()
        else:
            logger.error("No solution found")
            return {"status": "infeasible", "message": "No feasible solution exists"}
    
    def _extract_solution(self) -> Dict[str, Any]:
        """Extract solution from solved MILP"""
        solution = {
            "status": "optimal",
            "trains": {},
            "conflicts_resolved": [],
            "total_delay": 0,
            "throughput": 0
        }
        
        total_delay = 0
        
        for train_id, train in self.trains.items():
            train_solution = {
                "train_id": train_id,
                "segments": {},
                "total_delay": 0
            }
            
            for segment_id in train.route_segments:
                departure_time = self.departure_vars[train_id, segment_id].solution_value()
                arrival_time = self.arrival_vars[train_id, segment_id].solution_value()
                
                train_solution["segments"][segment_id] = {
                    "departure_time": departure_time,
                    "arrival_time": arrival_time,
                    "travel_time": arrival_time - departure_time
                }
            
            # Calculate total delay
            final_segment = train.route_segments[-1]
            scheduled_arrival = train.scheduled_arrival.timestamp() / 60
            actual_arrival = self.arrival_vars[train_id, final_segment].solution_value()
            delay = max(0, actual_arrival - scheduled_arrival)
            
            train_solution["total_delay"] = delay
            total_delay += delay
            
            solution["trains"][train_id] = train_solution
        
        solution["total_delay"] = total_delay
        solution["throughput"] = len(self.trains)
        
        # Identify resolved conflicts
        for train1_id, train2_id, segment_id in self.overtaking_vars.keys():
            if self.overtaking_vars[train1_id, train2_id, segment_id].solution_value() == 1:
                solution["conflicts_resolved"].append({
                    "type": "overtaking",
                    "train1": train1_id,
                    "train2": train2_id,
                    "segment": segment_id
                })
        
        return solution
    
    def _generate_time_points(self) -> List[float]:
        """Generate time points for optimization horizon"""
        start_time = 0
        end_time = self.time_horizon * 60  # Convert hours to minutes
        time_points = []
        
        current_time = start_time
        while current_time <= end_time:
            time_points.append(current_time)
            current_time += self.time_step
        
        return time_points
    
    def detect_conflicts(self) -> List[Conflict]:
        """Detect potential conflicts between trains"""
        conflicts = []
        
        for train1_id, train1 in self.trains.items():
            for train2_id, train2 in self.trains.items():
                if train1_id >= train2_id:  # Avoid duplicates
                    continue
                
                common_segments = set(train1.route_segments) & set(train2.route_segments)
                
                for segment_id in common_segments:
                    # Check for potential conflicts
                    if self._has_conflict(train1, train2, segment_id):
                        conflict = Conflict(
                            train1_id=train1_id,
                            train2_id=train2_id,
                            segment_id=segment_id,
                            conflict_time=datetime.now(),
                            conflict_type="potential",
                            severity="medium"
                        )
                        conflicts.append(conflict)
        
        self.conflicts = conflicts
        return conflicts
    
    def _has_conflict(self, train1: Train, train2: Train, segment_id: str) -> bool:
        """Check if two trains have a conflict on a segment"""
        # Simplified conflict detection
        # In reality, this would consider actual timing and speeds
        
        # Check if trains are on the same route and close in time
        time_diff = abs((train1.scheduled_departure - train2.scheduled_departure).total_seconds() / 60)
        
        # If trains depart within 30 minutes and share segments, potential conflict
        return time_diff < 30
    
    def get_recommendations(self, solution: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Generate recommendations based on optimization results"""
        recommendations = []
        
        if solution["status"] == "infeasible":
            recommendations.append({
                "type": "warning",
                "message": "Current schedule is infeasible. Consider reducing train frequency or increasing track capacity.",
                "priority": "high"
            })
            return recommendations
        
        # High delay recommendations
        for train_id, train_solution in solution["trains"].items():
            if train_solution["total_delay"] > 30:  # More than 30 minutes delay
                recommendations.append({
                    "type": "delay_warning",
                    "train_id": train_id,
                    "message": f"Train {train_id} has {train_solution['total_delay']:.1f} minutes delay",
                    "suggested_action": "Consider rescheduling or increasing priority",
                    "priority": "medium"
                })
        
        # Conflict resolution recommendations
        for conflict in solution["conflicts_resolved"]:
            recommendations.append({
                "type": "overtaking",
                "message": f"Train {conflict['train1']} should overtake {conflict['train2']} on segment {conflict['segment']}",
                "priority": "low"
            })
        
        return recommendations
