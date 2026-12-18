"""HEPmate's own assistant: tools, agent loop and language-model providers.

Layers (see docs/assistant.md):

* ``files``, ``jobs``, ``compact``, ``tools``: the tool layer. HEPmate commands run as subprocesses with
  ``--json --lang en`` (the same contract as for any other agent), file access is confined to the work folder by
  the code, and results are compacted to fit small contexts.
* ``providers``, ``loop``, ``prompt``, ``config``: the agent loop and a thin client for OpenAI-compatible
  chat endpoints (local servers such as Ollama or LM Studio and cloud APIs alike), with a JSON fallback for models
  without native tool calling.
* ``chat``: ``hepmate chat``, the assistant in a terminal. The graphical interface (``hepmate ui``) is built on the
  same loop.

The numbers always come from the programs and the code, never from the language model.
"""

STATE_DIR = ".hepmate-assistant"      # inside the work folder: job outputs and backups of edited files
