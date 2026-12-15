#!/bin/zsh
cd ../..
export HF_HUB_OFFLINE=1 MLX_MAX_OPS_PER_BUFFER=10 MLX_MAX_MB_PER_BUFFER=512
P=.venv/bin/python; D=audit/loop_train_20261205
$P $D/run.py A 800 > $D/A.log 2>&1
$P $D/run.py B 800 > $D/B.log 2>&1
echo done > $D/DONE
