#!/usr/bin/env python3
"""
Test script for TGaLoRA multi-benchmark framework
"""

import sys
sys.path.insert(0, '.')

from config.model_config import LoRAConfig, TemporalConfig, TrainingConfig
from datasets.benchmark_loader import BenchmarkLoader
from models.model_factory import ModelFactory

def test_config_system():
    """Test 1: Configuration system"""
    print("✓ Test 1: Config System")
    lora_cfg = LoRAConfig(rank=16, alpha=2)
    print(f"  LoRA rank={lora_cfg.rank}, alpha={lora_cfg.alpha}")
    
    temporal_cfg = TemporalConfig(embedding_dim=64)
    print(f"  Temporal embedding_dim={temporal_cfg.embedding_dim}")
    
    training_cfg = TrainingConfig()
    print(f"  Training learning_rate={training_cfg.learning_rate}, batch_size={training_cfg.batch_size}")

def test_benchmark_loader():
    """Test 2: Benchmark loader"""
    print("\n✓ Test 2: Benchmark Loader")
    loader = BenchmarkLoader()
    
    # Test synthetic data
    data = loader.load_dataset('synthetic', split='train')
    print(f"  Synthetic: {data['num_nodes']} nodes, {data['num_edges']} edges")
    print(f"  Features shape: {data['edge_feat'].shape}")
    
    # Test split support
    data_all = loader.load_dataset('synthetic', split='all')
    print(f"  Full dataset: {data_all['num_nodes']} nodes, {data_all['num_edges']} edges")

def test_model_factory():
    """Test 3: Model factory"""
    print("\n✓ Test 3: Model Factory")
    models = ModelFactory.list_models()
    print(f"  Available models: {len(models)} total")
    print(f"  Models: {list(models)[:3]}...")
    
    # Test model info
    info = ModelFactory.get_model_info('phi-2')
    print(f"  Phi-2: {info['hidden_size']} hidden, {info['num_layers']} layers")

def test_framework_integration():
    """Test 4: Framework integration"""
    print("\n✓ Test 4: Framework Integration")
    
    # Load a benchmark
    loader = BenchmarkLoader()
    data = loader.load_dataset('synthetic', split='train')
    print(f"  Loaded benchmark: {data['num_edges']} edges")
    
    # Get model config
    model_info = ModelFactory.get_model_info('gpt-neo-125M')
    print(f"  Model info retrieved: gpt-neo-125M ({model_info['total_params_M']}M params)")
    
    # Test configuration objects work together
    lora_cfg = LoRAConfig(rank=8, alpha=2)
    temporal_cfg = TemporalConfig(memory_dim=32, embedding_dim=32)
    training_cfg = TrainingConfig()
    print(f"  Configurations created successfully")

if __name__ == "__main__":
    print("=" * 50)
    print("TGaLoRA Framework Test Suite")
    print("=" * 50)
    
    try:
        test_config_system()
        test_benchmark_loader()
        test_model_factory()
        test_framework_integration()
        
        print("\n" + "=" * 50)
        print("✓ All Tests Passed!")
        print("=" * 50)
        
    except Exception as e:
        print(f"\n✗ Test Failed with Error:")
        print(f"  {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
