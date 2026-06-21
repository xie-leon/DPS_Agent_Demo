---
name: oee_loss_attribution
description: Use this skill to explain source-system OEE business exceptions and target misses without recalculating OEE.
---

# OEE Loss Attribution

## Purpose

Convert source-system OEE values into a short list of operational causes. Treat source-system metrics as correctly calculated by the business system.

## Procedure

1. Split work orders into:
   - OEE business exceptions: OEE < 0% or OEE > 100%.
   - normal OEE records: 0% <= OEE <= 100%.
2. For OEE business exceptions, explain likely operational causes:
   - OEE > 100%.
   - actual cycle much faster than theoretical cycle.
   - actual output much higher than target output.
   - finished count much higher than theoretical count.
   - high non-runtime ratio while OEE remains above 100%.
3. For normal OEE records, calculate device average source OEE and distribution.
4. For normal OEE devices below target, infer main reasons:
   - high non-runtime ratio -> 停机/等待时间占比高.
   - actual cycle slower than theoretical cycle -> 实际节拍慢于理论节拍.
   - quality rate below target -> 质量良率低于目标.
5. Rank supporting events from downtime, maintenance, and defects.

## Output Contract

Return:

- OEE business exception devices and reasons.
- normal OEE device distribution.
- below-target normal OEE devices and reasons.
- top downtime, maintenance, and defect evidence.
