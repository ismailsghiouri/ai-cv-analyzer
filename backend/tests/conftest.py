import os

# Tests must never hit the network: models are only loaded from the local Hugging Face
# cache. huggingface_hub reads this when first imported, so it is set before any test
# module imports it.
os.environ["HF_HUB_OFFLINE"] = "1"
