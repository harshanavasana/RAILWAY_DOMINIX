"""
Signal Detection and Classification Training Module
for Indian Railway Signal Recognition
"""
import os
import cv2
import numpy as np
import pandas as pd
import tensorflow as tf
from tensorflow.keras import layers, models, optimizers, callbacks
from tensorflow.keras.applications import MobileNetV2, EfficientNetB0
from tensorflow.keras.preprocessing.image import ImageDataGenerator
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import classification_report, confusion_matrix
import matplotlib.pyplot as plt
import seaborn as sns
import logging
from typing import Tuple, Dict, Any, List
import json
from pathlib import Path
import joblib

logger = logging.getLogger(__name__)

class SignalDetector:
    """
    Railway Signal Detection and Classification System
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.model = None
        self.label_encoder = LabelEncoder()
        self.class_names = []
        self.input_shape = (224, 224, 3)
        
        # Signal types for Indian Railways
        self.signal_types = {
            'red': 'Stop Signal',
            'yellow': 'Caution Signal', 
            'green': 'Proceed Signal',
            'double_yellow': 'Caution Proceed',
            'red_yellow': 'Stop and Caution',
            'flashing_yellow': 'Flashing Caution',
            'flashing_green': 'Flashing Proceed',
            'off': 'Signal Off/Dark'
        }
        
    def prepare_dataset(self, data_dir: str) -> Tuple[np.ndarray, np.ndarray]:
        """
        Prepare dataset for signal detection training
        
        Args:
            data_dir: Directory containing signal images organized by class
            
        Returns:
            X: Image data array
            y: Label array
        """
        images = []
        labels = []
        
        # Get all class directories
        class_dirs = [d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d))]
        
        for class_name in class_dirs:
            class_path = os.path.join(data_dir, class_name)
            image_files = [f for f in os.listdir(class_path) 
                          if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
            
            logger.info(f"Processing {len(image_files)} images for class: {class_name}")
            
            for image_file in image_files:
                image_path = os.path.join(class_path, image_file)
                try:
                    # Load and preprocess image
                    image = cv2.imread(image_path)
                    image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
                    image = cv2.resize(image, (self.input_shape[0], self.input_shape[1]))
                    image = image.astype(np.float32) / 255.0
                    
                    images.append(image)
                    labels.append(class_name)
                    
                except Exception as e:
                    logger.warning(f"Error loading image {image_path}: {e}")
                    continue
        
        X = np.array(images)
        y = np.array(labels)
        
        logger.info(f"Dataset prepared: {X.shape[0]} images, {len(np.unique(y))} classes")
        return X, y
    
    def create_data_generators(self, X: np.ndarray, y: np.ndarray) -> Tuple[Any, Any, Any]:
        """
        Create data generators for training and validation
        
        Args:
            X: Image data
            y: Labels
            
        Returns:
            train_gen, val_gen, test_gen: Data generators
        """
        # Encode labels
        y_encoded = self.label_encoder.fit_transform(y)
        self.class_names = self.label_encoder.classes_
        
        # Split data
        X_train, X_temp, y_train, y_temp = train_test_split(
            X, y_encoded, test_size=0.3, random_state=42, stratify=y_encoded
        )
        X_val, X_test, y_val, y_test = train_test_split(
            X_temp, y_temp, test_size=0.5, random_state=42, stratify=y_temp
        )
        
        # Data augmentation for training
        train_datagen = ImageDataGenerator(
            rotation_range=15,
            width_shift_range=0.1,
            height_shift_range=0.1,
            zoom_range=0.1,
            horizontal_flip=False,  # Don't flip railway signals
            brightness_range=[0.8, 1.2],
            shear_range=0.1,
            fill_mode='nearest'
        )
        
        # No augmentation for validation and test
        val_datagen = ImageDataGenerator()
        
        # Convert to categorical for multi-class classification
        y_train_cat = tf.keras.utils.to_categorical(y_train, len(self.class_names))
        y_val_cat = tf.keras.utils.to_categorical(y_val, len(self.class_names))
        
        # Create generators
        train_gen = train_datagen.flow(
            X_train, y_train_cat, 
            batch_size=self.config.get('batch_size', 32),
            shuffle=True
        )
        
        val_gen = val_datagen.flow(
            X_val, y_val_cat,
            batch_size=self.config.get('batch_size', 32),
            shuffle=False
        )
        
        return train_gen, val_gen, (X_test, y_test)
    
    def build_model(self) -> tf.keras.Model:
        """
        Build CNN model for signal detection
        
        Returns:
            Compiled Keras model
        """
        # Use EfficientNetB0 as base model
        base_model = EfficientNetB0(
            input_shape=self.input_shape,
            include_top=False,
            weights='imagenet'
        )
        
        # Freeze base model layers initially
        base_model.trainable = False
        
        # Add custom classification head
        model = models.Sequential([
            base_model,
            layers.GlobalAveragePooling2D(),
            layers.Dropout(0.2),
            layers.Dense(256, activation='relu'),
            layers.BatchNormalization(),
            layers.Dropout(0.3),
            layers.Dense(128, activation='relu'),
            layers.BatchNormalization(),
            layers.Dropout(0.2),
            layers.Dense(len(self.class_names), activation='softmax')
        ])
        
        # Compile model
        model.compile(
            optimizer=optimizers.Adam(learning_rate=0.001),
            loss='categorical_crossentropy',
            metrics=['accuracy', 'top_3_accuracy']
        )
        
        return model
    
    def train_model(self, train_gen: Any, val_gen: Any, test_data: Tuple) -> Dict[str, Any]:
        """
        Train the signal detection model
        
        Args:
            train_gen: Training data generator
            val_gen: Validation data generator
            test_data: Test data tuple (X_test, y_test)
            
        Returns:
            Training history and metrics
        """
        # Build model
        self.model = self.build_model()
        
        # Callbacks
        callbacks_list = [
            callbacks.EarlyStopping(
                monitor='val_accuracy',
                patience=10,
                restore_best_weights=True
            ),
            callbacks.ReduceLROnPlateau(
                monitor='val_loss',
                factor=0.5,
                patience=5,
                min_lr=1e-7
            ),
            callbacks.ModelCheckpoint(
                filepath=os.path.join(self.config['checkpoint_path'], 'signal_detector_best.h5'),
                monitor='val_accuracy',
                save_best_only=True,
                save_weights_only=False
            )
        ]
        
        # Train model
        history = self.model.fit(
            train_gen,
            epochs=self.config.get('epochs', 50),
            validation_data=val_gen,
            callbacks=callbacks_list,
            verbose=1
        )
        
        # Fine-tuning: Unfreeze base model and train with lower learning rate
        self.model.layers[0].trainable = True
        
        # Recompile with lower learning rate
        self.model.compile(
            optimizer=optimizers.Adam(learning_rate=0.0001),
            loss='categorical_crossentropy',
            metrics=['accuracy', 'top_3_accuracy']
        )
        
        # Continue training
        fine_tune_epochs = 20
        fine_tune_history = self.model.fit(
            train_gen,
            epochs=fine_tune_epochs,
            validation_data=val_gen,
            callbacks=callbacks_list,
            verbose=1
        )
        
        # Evaluate on test set
        X_test, y_test = test_data
        y_test_cat = tf.keras.utils.to_categorical(y_test, len(self.class_names))
        
        test_loss, test_accuracy, test_top3 = self.model.evaluate(
            X_test, y_test_cat, verbose=0
        )
        
        # Generate predictions for detailed analysis
        y_pred = self.model.predict(X_test)
        y_pred_classes = np.argmax(y_pred, axis=1)
        
        # Calculate metrics
        metrics = {
            'test_accuracy': test_accuracy,
            'test_top3_accuracy': test_top3,
            'test_loss': test_loss,
            'classification_report': classification_report(
                y_test, y_pred_classes, 
                target_names=self.class_names,
                output_dict=True
            ),
            'confusion_matrix': confusion_matrix(y_test, y_pred_classes)
        }
        
        # Plot training history
        self._plot_training_history(history, fine_tune_history)
        self._plot_confusion_matrix(metrics['confusion_matrix'])
        
        return {
            'history': history.history,
            'fine_tune_history': fine_tune_history.history,
            'metrics': metrics
        }
    
    def _plot_training_history(self, history: Any, fine_tune_history: Any):
        """Plot training history"""
        fig, axes = plt.subplots(2, 2, figsize=(15, 10))
        
        # Accuracy
        axes[0, 0].plot(history.history['accuracy'], label='Training')
        axes[0, 0].plot(history.history['val_accuracy'], label='Validation')
        axes[0, 0].plot(
            range(len(history.history['accuracy']), 
                  len(history.history['accuracy']) + len(fine_tune_history.history['accuracy'])),
            fine_tune_history.history['accuracy'], label='Fine-tune Training'
        )
        axes[0, 0].plot(
            range(len(history.history['val_accuracy']), 
                  len(history.history['val_accuracy']) + len(fine_tune_history.history['val_accuracy'])),
            fine_tune_history.history['val_accuracy'], label='Fine-tune Validation'
        )
        axes[0, 0].set_title('Model Accuracy')
        axes[0, 0].set_xlabel('Epoch')
        axes[0, 0].set_ylabel('Accuracy')
        axes[0, 0].legend()
        
        # Loss
        axes[0, 1].plot(history.history['loss'], label='Training')
        axes[0, 1].plot(history.history['val_loss'], label='Validation')
        axes[0, 1].plot(
            range(len(history.history['loss']), 
                  len(history.history['loss']) + len(fine_tune_history.history['loss'])),
            fine_tune_history.history['loss'], label='Fine-tune Training'
        )
        axes[0, 1].plot(
            range(len(history.history['val_loss']), 
                  len(history.history['val_loss']) + len(fine_tune_history.history['val_loss'])),
            fine_tune_history.history['val_loss'], label='Fine-tune Validation'
        )
        axes[0, 1].set_title('Model Loss')
        axes[0, 1].set_xlabel('Epoch')
        axes[0, 1].set_ylabel('Loss')
        axes[0, 1].legend()
        
        # Top-3 Accuracy
        axes[1, 0].plot(history.history['top_3_accuracy'], label='Training')
        axes[1, 0].plot(history.history['val_top_3_accuracy'], label='Validation')
        axes[1, 0].set_title('Top-3 Accuracy')
        axes[1, 0].set_xlabel('Epoch')
        axes[1, 0].set_ylabel('Top-3 Accuracy')
        axes[1, 0].legend()
        
        # Learning Rate (if available)
        if 'lr' in history.history:
            axes[1, 1].plot(history.history['lr'], label='Learning Rate')
            axes[1, 1].set_title('Learning Rate')
            axes[1, 1].set_xlabel('Epoch')
            axes[1, 1].set_ylabel('Learning Rate')
            axes[1, 1].set_yscale('log')
        
        plt.tight_layout()
        plt.savefig(os.path.join(self.config['checkpoint_path'], 'training_history.png'))
        plt.show()
    
    def _plot_confusion_matrix(self, cm: np.ndarray):
        """Plot confusion matrix"""
        plt.figure(figsize=(10, 8))
        sns.heatmap(
            cm, 
            annot=True, 
            fmt='d', 
            cmap='Blues',
            xticklabels=self.class_names,
            yticklabels=self.class_names
        )
        plt.title('Confusion Matrix - Signal Detection')
        plt.xlabel('Predicted')
        plt.ylabel('Actual')
        plt.tight_layout()
        plt.savefig(os.path.join(self.config['checkpoint_path'], 'confusion_matrix.png'))
        plt.show()
    
    def predict_signal(self, image: np.ndarray) -> Dict[str, Any]:
        """
        Predict signal type from image
        
        Args:
            image: Input image array
            
        Returns:
            Prediction results with confidence scores
        """
        if self.model is None:
            raise ValueError("Model not trained. Call train_model() first.")
        
        # Preprocess image
        if len(image.shape) == 3 and image.shape[2] == 3:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        
        image_resized = cv2.resize(image, (self.input_shape[0], self.input_shape[1]))
        image_normalized = image_resized.astype(np.float32) / 255.0
        image_batch = np.expand_dims(image_normalized, axis=0)
        
        # Make prediction
        predictions = self.model.predict(image_batch)
        predicted_class_idx = np.argmax(predictions[0])
        confidence = predictions[0][predicted_class_idx]
        
        # Get top 3 predictions
        top3_indices = np.argsort(predictions[0])[-3:][::-1]
        top3_predictions = [
            {
                'class': self.class_names[idx],
                'confidence': float(predictions[0][idx]),
                'description': self.signal_types.get(self.class_names[idx], 'Unknown')
            }
            for idx in top3_indices
        ]
        
        return {
            'predicted_class': self.class_names[predicted_class_idx],
            'confidence': float(confidence),
            'description': self.signal_types.get(self.class_names[predicted_class_idx], 'Unknown'),
            'top3_predictions': top3_predictions,
            'all_predictions': {
                self.class_names[i]: float(predictions[0][i]) 
                for i in range(len(self.class_names))
            }
        }
    
    def save_model(self, model_path: str):
        """Save trained model and metadata"""
        model_path = Path(model_path)
        model_path.mkdir(parents=True, exist_ok=True)
        
        # Save model
        self.model.save(model_path / 'signal_detector_model.h5')
        
        # Save label encoder and metadata
        joblib.dump(self.label_encoder, model_path / 'label_encoder.pkl')
        
        metadata = {
            'class_names': self.class_names.tolist(),
            'signal_types': self.signal_types,
            'input_shape': self.input_shape,
            'model_architecture': 'EfficientNetB0 + Custom Head'
        }
        
        with open(model_path / 'metadata.json', 'w') as f:
            json.dump(metadata, f, indent=2)
        
        logger.info(f"Model saved to {model_path}")
    
    def load_model(self, model_path: str):
        """Load trained model and metadata"""
        model_path = Path(model_path)
        
        # Load model
        self.model = tf.keras.models.load_model(model_path / 'signal_detector_model.h5')
        
        # Load label encoder and metadata
        self.label_encoder = joblib.load(model_path / 'label_encoder.pkl')
        self.class_names = self.label_encoder.classes_
        
        with open(model_path / 'metadata.json', 'r') as f:
            metadata = json.load(f)
            self.signal_types = metadata['signal_types']
            self.input_shape = tuple(metadata['input_shape'])
        
        logger.info(f"Model loaded from {model_path}")

def train_signal_detector(config: Dict[str, Any]):
    """
    Main training function for signal detection model
    
    Args:
        config: Configuration dictionary
    """
    logger.info("Starting signal detection model training...")
    
    # Initialize detector
    detector = SignalDetector(config)
    
    # Prepare dataset
    data_dir = config.get('data_dir', './data/raw/signal_images')
    if not os.path.exists(data_dir):
        logger.error(f"Data directory not found: {data_dir}")
        logger.info("Please organize your signal images in the following structure:")
        logger.info("data/raw/signal_images/")
        logger.info("├── red/")
        logger.info("├── yellow/")
        logger.info("├── green/")
        logger.info("├── double_yellow/")
        logger.info("└── ...")
        return
    
    X, y = detector.prepare_dataset(data_dir)
    
    # Create data generators
    train_gen, val_gen, test_data = detector.create_data_generators(X, y)
    
    # Train model
    results = detector.train_model(train_gen, val_gen, test_data)
    
    # Save model
    detector.save_model(config['model_signal_checkpoint_path'])
    
    # Print results
    logger.info(f"Training completed!")
    logger.info(f"Test Accuracy: {results['metrics']['test_accuracy']:.4f}")
    logger.info(f"Test Top-3 Accuracy: {results['metrics']['test_top3_accuracy']:.4f}")
    
    return results

if __name__ == "__main__":
    # Configuration
    config = {
        'data_dir': './data/raw/signal_images',
        'checkpoint_path': './models/checkpoints/signal_model',
        'model_signal_checkpoint_path': './models/checkpoints/signal_model',
        'batch_size': 32,
        'epochs': 50
    }
    
    # Setup logging
    logging.basicConfig(level=logging.INFO)
    
    # Train model
    train_signal_detector(config)
