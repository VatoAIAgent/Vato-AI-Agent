# Vato AI Agent

An open-source, desktop-focused AI coding agent developed with Python and CustomTkinter.

<p align="center">
  <img src="https://fstpic.com/uploads/mqobuv6m-swszj3.png" alt="Vato AI Agent" width="900">
</p>

<p align="center">
  <img src="https://fstpic.com/uploads/mq87gcyi-ww907c.jpg" alt="Vato AI Agent" width="900">
</p>

## Overview

Vato AI Agent is a development environment that provides file editing, terminal commands, code completion, error analysis, LSP integration, and AI-powered multi-step task execution.

## Free AI Access

I provide free access to DeepSeek models whenever possible, covering the costs within my available resources. My goal is to make AI-powered software development accessible to everyone.

## Features

- VS Code-like editor and project explorer
- Local and remote AI model support
- DeepSeek, OpenAI, Anthropic, Google, Kimi, xAI, OpenRouter, Azure, and Ollama
- Intelligent file search and symbol indexing
- Terminal, task execution, and automatic verification
- Auto-save and session history
- Prompt, context, and session memory
- Python analysis powered by Ruff and Pyright
- Security checks before file write operations
- Configurable AI autonomy and terminal approval system
- PyInstaller support for Windows

## Requirements

- Windows 10/11
- Python 3.11 or later
- If using Ollama, it must be installed and running
- Internet access

## Installation

git clone https://github.com/VatoAIAgent/Vato-AI-Agent.git <br>
cd Vato-AI-Agent <br>
python -m venv .venv <br>
.venv\Scripts\activate <br>
pip install -r requirements.txt <br>
python main.py

## Model Configuration

Launch the application and select your model provider from **Settings > AI**.

Supported integrations:

- Ollama: Local models
- DeepSeek
- OpenAI
- Anthropic
- Google
- Kimi
- xAI
- OpenRouter
- Azure

API keys are stored in the application settings. The application can also use the `vato.tr` API endpoint for automatic model configuration.

## Ollama

By default, Ollama is expected to be available at:

localhost:11434

After installing a model in Ollama, you can select it from the application settings:

ollama pull qwen3.5:2b

## Building a Windows Executable

build.bat

Output:

dist\VatoAIAgent\VatoAIAgent.exe

## Project Structure

core/   AI, model, file, security, and terminal infrastructure<br>
ui/     Desktop interface and controls<br>
utils/  Shared utility components<br>
assets/ Icons and notification resources<br>
main.py Application entry point

## Security

Vato AI Agent uses validation layers for file write operations and terminal commands. An approval mechanism can be configured for potentially disruptive terminal operations.
