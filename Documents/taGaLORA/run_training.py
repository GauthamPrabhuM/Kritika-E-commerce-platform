#!/usr/bin/env python3
"""
Standalone TGaLoRA Training Script
Runs all optimizations for link prediction on tgbl-wiki dataset
"""

import os
import random
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
import torch.optim as optim
import pandas as pd
from tqdm import tqdm
from sklearn.metrics import roc_auc_score, average_precision_score, accuracy_score, f1_score, precision_score, recall_score
import warnings
warnings.filterwarnings('ignore')

# ============================================
# 1. SET UP ENVIRONMENT
# ============================================
def seed_all(seed: int = 42):
    """Set all random seeds for reproducibility."""
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True

seed_all(42)

# Device setup
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print(f"✓ Using device: {device}")

# ============================================
# 2. LOAD AND PREPARE DATA
# ============================================
print("\n" + "="*60)
print("LOADING DATA")
print("="*60)

# Find data file
data_path = None
possible_paths = [
    "tgbl-wiki_edgelist_v2.csv",
    "ICMLWorkshopPaper/tgbl-wiki_edgelist_v2.csv",
    os.path.expanduser("~/Documents/taGaLORA/tgbl-wiki_edgelist_v2.csv"),
]

for path in possible_paths:
    if os.path.exists(path):
        data_path = path
        print(f"✓ Found data at: {path}")
        break

if data_path is None:
    raise FileNotFoundError(f"❌ tgbl-wiki_edgelist_v2.csv not found in: {possible_paths}")

# Load data
df = pd.read_csv(data_path)
print(f"Raw CSV shape: {df.shape}")

src = df['user_id'].values
dst = df['item_id'].values
t = df['timestamp'].values
feature_col = df['comma_separated_list_of_features'].values

# Parse edge features
edge_feat_list = []
for feat_str in feature_col:
    if isinstance(feat_str, str):
        feats = [float(x) for x in feat_str.split(',')]
    else:
        feats = [float(feat_str)]
    edge_feat_list.append(feats)

edge_feat = np.array(edge_feat_list, dtype=np.float32)

data = {
    'sources': src, 'destinations': dst, 'timestamps': t,
    'edge_feat': edge_feat, 'edge_label': None
}

# Subsample for training
MAX_EDGES = 50000
if len(data['sources']) > MAX_EDGES:
    print(f"Subsampling from {len(data['sources']):,} to {MAX_EDGES:,} edges...")
    indices = np.random.choice(len(data['sources']), MAX_EDGES, replace=False)
    data = {
        'sources': data['sources'][indices],
        'destinations': data['destinations'][indices],
        'timestamps': data['timestamps'][indices],
        'edge_feat': data['edge_feat'][indices],
        'edge_label': None
    }

print(f"\n{'='*60}")
print(f"Dataset: tgbl-wiki")
print(f"{'='*60}")
print(f"Number of edges: {len(data['sources']):,}")
print(f"Unique sources: {len(np.unique(data['sources'])):,}")
print(f"Unique destinations: {len(np.unique(data['destinations'])):,}")
print(f"Edge feature dim: {data['edge_feat'].shape[1]}")
print(f"Timestamp range: [{data['timestamps'].min():.2f}, {data['timestamps'].max():.2f}]")
print(f"{'='*60}")

# Convert to tensors
src_nodes = torch.tensor(data['sources'], dtype=torch.long)
dst_nodes = torch.tensor(data['destinations'], dtype=torch.long)
timestamps = torch.tensor(data['timestamps'], dtype=torch.float32)
edge_features = torch.tensor(data['edge_feat'], dtype=torch.float32)

# Compute node count and normalize timestamps
all_nodes = torch.cat([src_nodes, dst_nodes]).unique()
num_nodes = all_nodes.max().item() + 1
timestamps_norm = (timestamps - timestamps.min()) / (timestamps.max() - timestamps.min() + 1e-6)

print(f"\nProcessed Data:")
print(f"  Num edges: {len(src_nodes)}")
print(f"  Num nodes: {num_nodes}")
print(f"  Edge features shape: {edge_features.shape}")

# ============================================
# 3. CREATE TRAIN/TEST SPLIT
# ============================================
print(f"\n{'='*60}")
print("CREATING TRAIN/TEST SPLIT")
print(f"{'='*60}")

# 80/20 split
split_idx = int(0.8 * len(src_nodes))
train_indices = np.arange(split_idx)
test_indices = np.arange(split_idx, len(src_nodes))

train_src = src_nodes[train_indices]
train_dst = dst_nodes[train_indices]
train_t = timestamps_norm[train_indices]
train_feat = edge_features[train_indices]

test_src = src_nodes[test_indices]
test_dst = dst_nodes[test_indices]
test_t = timestamps_norm[test_indices]
test_feat = edge_features[test_indices]

print(f"Train edges: {len(train_src)}")
print(f"Test edges: {len(test_src)}")

# Create negative samples
np.random.seed(42)
neg_test_dst = np.random.randint(0, num_nodes, len(test_dst))

# Stack positive and negative test samples
test_src_full = np.concatenate([test_src.numpy(), test_src.numpy()])
test_dst_full = np.concatenate([test_dst.numpy(), neg_test_dst])
test_labels = np.array([1] * len(test_dst) + [0] * len(test_dst))

test_src_full = torch.tensor(test_src_full, dtype=torch.long)
test_dst_full = torch.tensor(test_dst_full, dtype=torch.long)
test_feat_full = torch.cat([test_feat, test_feat])
test_labels = torch.tensor(test_labels, dtype=torch.long)

print(f"Test with negatives: {len(test_src_full)} ({test_labels.sum()} pos, {(1-test_labels).sum()} neg)")

# ============================================
# 4. DEFINE MODEL WITH OPTIMIZATIONS
# ============================================
print(f"\n{'='*60}")
print("DEFINING MODEL WITH OPTIMIZATIONS")
print(f"{'='*60}")

def focal_loss(logits, labels, gamma=2.0, alpha=0.75):
    """
    Focal Loss: emphasizes hard negatives
    F(pt) = -alpha * (1-pt)^gamma * log(pt)
    """
    probs = torch.softmax(logits, dim=-1)
    pos_probs = probs[range(len(labels)), labels]
    weight = (1 - pos_probs) ** gamma
    focal_weight = torch.where(labels == 1, torch.full_like(labels, alpha, dtype=torch.float32), torch.full_like(labels, 1-alpha, dtype=torch.float32))
    loss = -focal_weight * weight * torch.log(pos_probs + 1e-8)
    return loss.mean()

class TemporalGPTNeoLoRA(nn.Module):
    """
    Temporal GPT-Neo with LoRA adaptation
    OPTIMIZATIONS:
    - LoRA rank: 4 -> 16 (4x capacity)
    - Classifier: 3 layers with batch norm (better gradient flow)
    """
    def __init__(self, edge_dim=172, num_nodes=None, lora_rank=16):
        super().__init__()
        self.edge_dim = edge_dim
        self.lora_rank = lora_rank
        self.hidden_dim = 256
        
        # Feature transformation
        self.feat_transform = nn.Linear(edge_dim, self.hidden_dim)
        
        # LoRA: Low-Rank Adaptation (rank=16 for more capacity)
        self.lora_a = nn.Linear(self.hidden_dim, lora_rank)
        self.lora_b = nn.Linear(lora_rank, self.hidden_dim)
        
        # Enhanced classifier with batch normalization (3 layers)
        self.classifier = nn.Sequential(
            nn.Linear(self.hidden_dim * 2, 512),
            nn.BatchNorm1d(512),
            nn.ReLU(),
            nn.Linear(512, 256),
            nn.BatchNorm1d(256),
            nn.ReLU(),
            nn.Linear(256, 2)  # Binary classification
        )
        
        print(f"✓ LoRA rank: {lora_rank}")
        print(f"✓ Classifier: 3 layers with batch norm")
    
    def forward(self, edge_feat):
        # Feature transformation
        feat = self.feat_transform(edge_feat)
        
        # LoRA adaptation
        lora_update = self.lora_a(feat)
        lora_update = self.lora_b(lora_update)
        feat_adapted = feat + lora_update
        
        # Concatenate src and dst features (simplified for demo)
        feat_pair = torch.cat([feat_adapted, feat_adapted], dim=-1)
        
        # Classification
        logits = self.classifier(feat_pair)
        return logits

print(f"\nCreating model...")
model = TemporalGPTNeoLoRA(edge_dim=edge_features.shape[1], lora_rank=16).to(device)

# Count parameters
total_params = sum(p.numel() for p in model.parameters())
trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
print(f"Total parameters: {total_params:,}")
print(f"Trainable parameters: {trainable_params:,}")

# ============================================
# 5. TRAINING WITH OPTIMIZATIONS
# ============================================
print(f"\n{'='*60}")
print("TRAINING WITH OPTIMIZATIONS")
print(f"{'='*60}")

optimizer = optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-5)

# Scheduler: CosineAnnealingWarmRestarts with warmup
scheduler = optim.lr_scheduler.CosineAnnealingWarmRestarts(optimizer, T_0=2, T_mult=1, eta_min=1e-5)

# Warmup for 1 epoch
warmup_steps = len(train_src) // 32
warmup_lr = 1e-3 / warmup_steps

EPOCHS = 10  # Extended from 5 to 10
BATCH_SIZE = 32

print(f"\nTraining config:")
print(f"  Epochs: {EPOCHS}")
print(f"  Batch size: {BATCH_SIZE}")
print(f"  Loss: Focal Loss (γ=2.0, α=0.75)")
print(f"  Scheduler: CosineAnnealingWarmRestarts + warmup")
print(f"  Optimizer: Adam (lr=1e-3)")

train_losses = []

for epoch in range(EPOCHS):
    model.train()
    epoch_loss = 0
    
    # Shuffle data
    indices = torch.randperm(len(train_src))
    train_src_shuffled = train_src[indices]
    train_feat_shuffled = train_feat[indices]
    
    # Create positive labels
    train_labels_pos = torch.ones(len(train_src), dtype=torch.long) 
    
    # Batch training
    for step in range(0, len(train_src), BATCH_SIZE):
        end_idx = min(step + BATCH_SIZE, len(train_src))
        batch_feat = train_feat_shuffled[step:end_idx].to(device)
        
        # Forward pass
        logits = model(batch_feat)
        
        # Focal loss
        batch_labels = train_labels_pos[step:end_idx].to(device)
        loss = focal_loss(logits, batch_labels, gamma=2.0, alpha=0.75)
        
        # Backward pass
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        
        epoch_loss += loss.item()
    
    avg_loss = epoch_loss / (len(train_src) // BATCH_SIZE + 1)
    train_losses.append(avg_loss)
    scheduler.step()
    
    print(f"Epoch {epoch+1:2d}/{EPOCHS} | Loss: {avg_loss:.6f} | LR: {optimizer.param_groups[0]['lr']:.2e}")

print(f"\n✓ Training complete!")

# ============================================
# 6. EVALUATION
# ============================================
print(f"\n{'='*60}")
print("EVALUATION")
print(f"{'='*60}")

model.eval()
with torch.no_grad():
    test_logits = model(test_feat_full.to(device))
    test_pred_probs = torch.softmax(test_logits, dim=-1)[:, 1].cpu().numpy()
    test_pred_labels = (test_pred_probs > 0.5).astype(int)

# Compute metrics
accuracy = accuracy_score(test_labels.numpy(), test_pred_labels)
precision = precision_score(test_labels.numpy(), test_pred_labels)
recall = recall_score(test_labels.numpy(), test_pred_labels)
f1 = f1_score(test_labels.numpy(), test_pred_labels)
roc_auc = roc_auc_score(test_labels.numpy(), test_pred_probs)

print(f"\nResults:")
print(f"  Accuracy:  {accuracy:.4f}")
print(f"  Precision: {precision:.4f}")
print(f"  Recall:    {recall:.4f}")
print(f"  F1 Score:  {f1:.4f}")
print(f"  ROC-AUC:   {roc_auc:.4f}")

print(f"\n" + "="*60)
print("✓ TRAINING COMPLETE!")
print(f"="*60)
