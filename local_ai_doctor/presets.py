"""Editable address suggestions, not evidence that a runtime is installed or running."""

# Display name, loopback API base URL, official reference. No discovery on import.
PRESETS: tuple[tuple[str, str, str], ...] = (
    (
        "Ollama",
        "http://127.0.0.1:11434/v1",
        "https://docs.ollama.com/api/openai-compatibility",
    ),
    (
        "LM Studio",
        "http://127.0.0.1:1234/v1",
        "https://lmstudio.ai/docs/developer/openai-compat",
    ),
    (
        "PolyStrata",
        "http://127.0.0.1:8080/v1",
        "https://github.com/simplexai-labs/PolyStrata/blob/main/docs/AI_SETUP.md",
    ),
    (
        "Strata",
        "http://127.0.0.1:8080/v1",
        "https://github.com/Niko1221/Strata/blob/main/docs/DETAILS.md",
    ),
)
