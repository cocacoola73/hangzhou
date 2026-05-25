# ComfyUI Workflow Files

Put the optimized ComfyUI API workflow here.

Recommended files:

- `operator_qwen_template.json`: one optimized single-branch workflow template.
- `patches/*.json`: per-background node values if each background needs different assets or prompts.

The app should eventually replace only these values per job:

- DSLR selected image path.
- Background back image path.
- Background front image path.
- Optional mask image path.
- Output filename prefix, using the job ID.

Keep the workflow single-branch for event operation.
