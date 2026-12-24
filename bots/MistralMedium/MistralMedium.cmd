@echo off
cd /d "%~dp0..\.."
".venv\Scripts\python.exe" -m tank_llm MistralMedium %*
