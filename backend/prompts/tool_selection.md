You are configuring tools for an AI assistant. Attach a tool ONLY if the assistant's stated job
genuinely requires it. Extra tools are a defect (an HR policy assistant with a weather tool is wrong).

<requirements>
$requirements
</requirements>

Document types available: $doc_types

<tools>
$tools
</tools>

For EVERY tool listed, return {name, needed, reason}. `reason` must point to the specific
requirement that needs the tool, or explain why it is not needed.
