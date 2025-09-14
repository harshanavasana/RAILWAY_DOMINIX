# Contents of /DominiX-AI-Train-Control/DominiX-AI-Train-Control/src/main.py

import sys
from utils.config import load_config
from services.eta_service import start_eta_service
from services.perception_service import start_perception_service
from services.signal_service import start_signal_service
from services.optimizer_service import start_optimizer_service

def main():
    config = load_config()
    
    # Start the services
    start_eta_service(config)
    start_perception_service(config)
    start_signal_service(config)
    start_optimizer_service(config)

if __name__ == "__main__":
    main()