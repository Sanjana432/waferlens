# Engineering walkthrough

## Reproduce the comparison

Use the [README setup](README.md) to start the bundled demo and run the checks.

Run the same failure map with four-neighbor and eight-neighbor connectivity, then inspect one diagonally touching cluster.

## Verify the result

The sample has 12 failed dies under either option. Their connectivity changes from 12 clusters to 1, leaving the failure count fixed.

## Explain the tradeoff

Spatial grouping supports defect triage. Cluster shape is an observation. Assigning a manufacturing root cause requires multiple wafers, process metadata, and replication.
