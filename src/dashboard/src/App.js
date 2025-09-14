import React, { useState, useEffect, useCallback } from 'react';
import { 
  Container, 
  Grid, 
  Paper, 
  Typography, 
  Box, 
  Card, 
  CardContent,
  Alert,
  Chip,
  LinearProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  IconButton,
  Tooltip,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Switch,
  FormControlLabel
} from '@mui/material';
import {
  Refresh,
  Warning,
  CheckCircle,
  Error,
  Train,
  Schedule,
  Speed,
  LocationOn,
  Timeline,
  Settings,
  Notifications,
  Visibility,
  VisibilityOff
} from '@mui/icons-material';
import { Line, Bar, Pie } from 'react-chartjs-2';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Title,
  Tooltip as ChartTooltip,
  Legend,
  ArcElement,
} from 'chart.js';

// Register Chart.js components
ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Title,
  ChartTooltip,
  Legend,
  ArcElement
);

// Import components
import TrainTable from './components/TrainTable';
import SignalStatus from './components/SignalStatus';
import ConflictAlert from './components/ConflictAlert';

const App = () => {
  // State management
  const [trains, setTrains] = useState([]);
  const [conflicts, setConflicts] = useState([]);
  const [signals, setSignals] = useState([]);
  const [etaPredictions, setEtaPredictions] = useState([]);
  const [systemStatus, setSystemStatus] = useState('operational');
  const [lastUpdated, setLastUpdated] = useState(new Date());
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  
  // Dashboard settings
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [refreshInterval, setRefreshInterval] = useState(30); // seconds
  const [selectedRegion, setSelectedRegion] = useState('all');
  const [showPredictions, setShowPredictions] = useState(true);
  const [settingsOpen, setSettingsOpen] = useState(false);
  
  // Real-time data fetching
  const fetchData = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      
      // Fetch data from backend APIs
      const [trainsResponse, conflictsResponse, signalsResponse, etaResponse] = await Promise.all([
        fetch('/api/trains'),
        fetch('/api/conflicts'),
        fetch('/api/signals'),
        fetch('/api/eta-predictions')
      ]);
      
      if (!trainsResponse.ok || !conflictsResponse.ok || !signalsResponse.ok || !etaResponse.ok) {
        throw new Error('Failed to fetch data from server');
      }
      
      const [trainsData, conflictsData, signalsData, etaData] = await Promise.all([
        trainsResponse.json(),
        conflictsResponse.json(),
        signalsResponse.json(),
        etaResponse.json()
      ]);
      
      setTrains(trainsData);
      setConflicts(conflictsData);
      setSignals(signalsData);
      setEtaPredictions(etaData);
      setLastUpdated(new Date());
      
      // Update system status based on conflicts
      const highPriorityConflicts = conflictsData.filter(c => c.severity === 'high');
      setSystemStatus(highPriorityConflicts.length > 0 ? 'critical' : 'operational');
      
    } catch (err) {
      setError(err.message);
      console.error('Error fetching data:', err);
    } finally {
      setLoading(false);
    }
  }, []);
  
  // Auto-refresh effect
  useEffect(() => {
    if (autoRefresh) {
      const interval = setInterval(fetchData, refreshInterval * 1000);
      return () => clearInterval(interval);
    }
  }, [autoRefresh, refreshInterval, fetchData]);
  
  // Initial data fetch
  useEffect(() => {
    fetchData();
  }, [fetchData]);
  
  // Chart data preparation
  const getDelayChartData = () => {
    const delays = trains.map(train => ({
      train: train.train_number,
      delay: train.delay_minutes || 0
    }));
    
    return {
      labels: delays.slice(0, 10).map(d => d.train),
      datasets: [
        {
          label: 'Delay (minutes)',
          data: delays.slice(0, 10).map(d => d.delay),
          backgroundColor: delays.slice(0, 10).map(d => 
            d.delay > 30 ? '#f44336' : d.delay > 15 ? '#ff9800' : '#4caf50'
          ),
          borderColor: '#1976d2',
          borderWidth: 1,
        },
      ],
    };
  };
  
  const getThroughputChartData = () => {
    const hours = Array.from({ length: 24 }, (_, i) => `${i}:00`);
    const throughput = hours.map(hour => {
      // Simulate throughput data (in reality, this would come from the backend)
      return Math.floor(Math.random() * 50) + 20;
    });
    
    return {
      labels: hours,
      datasets: [
        {
          label: 'Trains per Hour',
          data: throughput,
          borderColor: '#1976d2',
          backgroundColor: 'rgba(25, 118, 210, 0.1)',
          tension: 0.4,
        },
      ],
    };
  };
  
  const getConflictSeverityData = () => {
    const severityCounts = conflicts.reduce((acc, conflict) => {
      acc[conflict.severity] = (acc[conflict.severity] || 0) + 1;
      return acc;
    }, {});
    
    return {
      labels: Object.keys(severityCounts),
      datasets: [
        {
          data: Object.values(severityCounts),
          backgroundColor: [
            '#4caf50', // low - green
            '#ff9800', // medium - orange
            '#f44336'  // high - red
          ],
          borderWidth: 2,
          borderColor: '#fff',
        },
      ],
    };
  };
  
  // Chart options
  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        position: 'top',
      },
      title: {
        display: true,
        text: 'Real-time Railway Analytics',
      },
    },
    scales: {
      y: {
        beginAtZero: true,
      },
    },
  };
  
  // Filter trains by region
  const filteredTrains = trains.filter(train => 
    selectedRegion === 'all' || train.region === selectedRegion
  );
  
  // Calculate KPIs
  const kpis = {
    totalTrains: filteredTrains.length,
    onTimeTrains: filteredTrains.filter(t => (t.delay_minutes || 0) <= 5).length,
    delayedTrains: filteredTrains.filter(t => (t.delay_minutes || 0) > 5).length,
    averageDelay: filteredTrains.reduce((sum, t) => sum + (t.delay_minutes || 0), 0) / filteredTrains.length || 0,
    activeConflicts: conflicts.length,
    systemUptime: '99.8%' // This would be calculated from actual data
  };
  
  const onTimePercentage = kpis.totalTrains > 0 ? (kpis.onTimeTrains / kpis.totalTrains) * 100 : 0;
  
  return (
    <Container maxWidth="xl" sx={{ mt: 4, mb: 4 }}>
      {/* Header */}
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
        <Typography variant="h4" component="h1" gutterBottom>
          DominiX AI Train Control Dashboard
        </Typography>
        <Box sx={{ display: 'flex', gap: 2, alignItems: 'center' }}>
          <Chip 
            icon={systemStatus === 'critical' ? <Error /> : <CheckCircle />}
            label={systemStatus === 'critical' ? 'Critical Issues' : 'System Operational'}
            color={systemStatus === 'critical' ? 'error' : 'success'}
            variant="outlined"
          />
          <IconButton onClick={fetchData} disabled={loading}>
            <Refresh />
          </IconButton>
          <IconButton onClick={() => setSettingsOpen(true)}>
            <Settings />
          </IconButton>
        </Box>
      </Box>
      
      {/* Error Alert */}
      {error && (
        <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}
      
      {/* KPI Cards */}
      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid item xs={12} sm={6} md={2}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <Train color="primary" sx={{ mr: 1 }} />
                <Typography variant="h6">Total Trains</Typography>
              </Box>
              <Typography variant="h4" color="primary">
                {kpis.totalTrains}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        
        <Grid item xs={12} sm={6} md={2}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <CheckCircle color="success" sx={{ mr: 1 }} />
                <Typography variant="h6">On Time</Typography>
              </Box>
              <Typography variant="h4" color="success.main">
                {Math.round(onTimePercentage)}%
              </Typography>
              <LinearProgress 
                variant="determinate" 
                value={onTimePercentage} 
                sx={{ mt: 1 }}
              />
            </CardContent>
          </Card>
        </Grid>
        
        <Grid item xs={12} sm={6} md={2}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <Warning color="warning" sx={{ mr: 1 }} />
                <Typography variant="h6">Delayed</Typography>
              </Box>
              <Typography variant="h4" color="warning.main">
                {kpis.delayedTrains}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        
        <Grid item xs={12} sm={6} md={2}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <Schedule color="info" sx={{ mr: 1 }} />
                <Typography variant="h6">Avg Delay</Typography>
              </Box>
              <Typography variant="h4" color="info.main">
                {Math.round(kpis.averageDelay)}m
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        
        <Grid item xs={12} sm={6} md={2}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <Error color="error" sx={{ mr: 1 }} />
                <Typography variant="h6">Conflicts</Typography>
              </Box>
              <Typography variant="h4" color="error.main">
                {kpis.activeConflicts}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        
        <Grid item xs={12} sm={6} md={2}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                <Timeline color="secondary" sx={{ mr: 1 }} />
                <Typography variant="h6">Uptime</Typography>
              </Box>
              <Typography variant="h4" color="secondary.main">
                {kpis.systemUptime}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>
      
      {/* Charts Row */}
      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid item xs={12} md={6}>
          <Paper sx={{ p: 2, height: 300 }}>
            <Typography variant="h6" gutterBottom>
              Train Delays
            </Typography>
            <Box sx={{ height: 250 }}>
              <Bar data={getDelayChartData()} options={chartOptions} />
            </Box>
          </Paper>
        </Grid>
        
        <Grid item xs={12} md={6}>
          <Paper sx={{ p: 2, height: 300 }}>
            <Typography variant="h6" gutterBottom>
              Hourly Throughput
            </Typography>
            <Box sx={{ height: 250 }}>
              <Line data={getThroughputChartData()} options={chartOptions} />
            </Box>
          </Paper>
        </Grid>
      </Grid>
      
      {/* Conflict Alerts */}
      {conflicts.length > 0 && (
        <Paper sx={{ p: 2, mb: 3 }}>
          <Typography variant="h6" gutterBottom>
            Active Conflicts & Alerts
          </Typography>
          {conflicts.map((conflict, index) => (
            <ConflictAlert key={index} conflict={conflict} />
          ))}
        </Paper>
      )}
      
      {/* Main Content Grid */}
      <Grid container spacing={3}>
        {/* Train Table */}
        <Grid item xs={12} lg={8}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h6" gutterBottom>
              Train Status
            </Typography>
            <TrainTable trains={filteredTrains} loading={loading} />
          </Paper>
        </Grid>
        
        {/* Signal Status */}
        <Grid item xs={12} lg={4}>
          <Paper sx={{ p: 2, height: 400 }}>
            <Typography variant="h6" gutterBottom>
              Signal Status
            </Typography>
            <SignalStatus signals={signals} />
          </Paper>
        </Grid>
        
        {/* ETA Predictions */}
        {showPredictions && (
          <Grid item xs={12}>
            <Paper sx={{ p: 2 }}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
                <Typography variant="h6">
                  AI ETA Predictions
                </Typography>
                <IconButton onClick={() => setShowPredictions(false)}>
                  <VisibilityOff />
                </IconButton>
              </Box>
              <TableContainer>
                <Table>
                  <TableHead>
                    <TableRow>
                      <TableCell>Train</TableCell>
                      <TableCell>Current Station</TableCell>
                      <TableCell>Predicted ETA</TableCell>
                      <TableCell>Confidence</TableCell>
                      <TableCell>Delay Risk</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {etaPredictions.map((prediction, index) => (
                      <TableRow key={index}>
                        <TableCell>{prediction.train_number}</TableCell>
                        <TableCell>{prediction.current_station}</TableCell>
                        <TableCell>{prediction.predicted_eta}</TableCell>
                        <TableCell>
                          <Chip 
                            label={`${prediction.confidence}%`}
                            color={prediction.confidence > 80 ? 'success' : prediction.confidence > 60 ? 'warning' : 'error'}
                            size="small"
                          />
                        </TableCell>
                        <TableCell>
                          <Chip 
                            label={prediction.delay_risk}
                            color={prediction.delay_risk === 'Low' ? 'success' : prediction.delay_risk === 'Medium' ? 'warning' : 'error'}
                            size="small"
                          />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </Paper>
          </Grid>
        )}
      </Grid>
      
      {/* Last Updated */}
      <Box sx={{ mt: 3, textAlign: 'center' }}>
        <Typography variant="body2" color="text.secondary">
          Last updated: {lastUpdated.toLocaleTimeString()}
        </Typography>
      </Box>
      
      {/* Settings Dialog */}
      <Dialog open={settingsOpen} onClose={() => setSettingsOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>Dashboard Settings</DialogTitle>
        <DialogContent>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 2 }}>
            <FormControlLabel
              control={
                <Switch
                  checked={autoRefresh}
                  onChange={(e) => setAutoRefresh(e.target.checked)}
                />
              }
              label="Auto Refresh"
            />
            
            <FormControl fullWidth>
              <InputLabel>Refresh Interval</InputLabel>
              <Select
                value={refreshInterval}
                onChange={(e) => setRefreshInterval(e.target.value)}
              >
                <MenuItem value={10}>10 seconds</MenuItem>
                <MenuItem value={30}>30 seconds</MenuItem>
                <MenuItem value={60}>1 minute</MenuItem>
                <MenuItem value={300}>5 minutes</MenuItem>
              </Select>
            </FormControl>
            
            <FormControl fullWidth>
              <InputLabel>Region Filter</InputLabel>
              <Select
                value={selectedRegion}
                onChange={(e) => setSelectedRegion(e.target.value)}
              >
                <MenuItem value="all">All Regions</MenuItem>
                <MenuItem value="north">Northern Railway</MenuItem>
                <MenuItem value="south">Southern Railway</MenuItem>
                <MenuItem value="east">Eastern Railway</MenuItem>
                <MenuItem value="west">Western Railway</MenuItem>
                <MenuItem value="central">Central Railway</MenuItem>
              </Select>
            </FormControl>
            
            <FormControlLabel
              control={
                <Switch
                  checked={showPredictions}
                  onChange={(e) => setShowPredictions(e.target.checked)}
                />
              }
              label="Show ETA Predictions"
            />
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setSettingsOpen(false)}>Close</Button>
        </DialogActions>
      </Dialog>
    </Container>
  );
};

export default App;
