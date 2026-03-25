from __future__ import annotations

import argparse
import copy
import json
import os
import errno
import socket
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from autonovel.config import load_runtime_env
from autonovel.idea_generator import (
    DEFAULT_NOVEL_TYPE,
    NOVEL_TYPE_OPTIONS,
    IdeaPackOptions,
    generate_idea_pack,
)
from autonovel.service import GenerationOptions, generate_novel, inspect_project, load_project_snapshot
from autonovel.utils import chapter_heading, ensure_dir, timestamp_slug, write_json, write_text


BASE_DIR = Path(__file__).resolve().parent.parent
EXAMPLE_SPEC_PATH = BASE_DIR / "examples" / "spec.example.json"
DEFAULT_OUTPUT_DIR = BASE_DIR / "outputs"
DEFAULT_DOTENV_PATH = BASE_DIR / ".env"
CUSTOM_MODEL_OPTION = "__custom__"
MODEL_OPTIONS = [
    {
        "value": "mimo-v2-flash",
        "label": "小米 MiMo · mimo-v2-flash",
        "description": "MiMo 系列的更快版本，适合低延迟场景。",
    },
    {
        "value": "mimo-v2-pro",
        "label": "小米 MiMo · mimo-v2-pro",
        "description": "当前项目已接通的小米模型。",
    },
    {
        "value": "gpt-5.4",
        "label": "OpenAI · gpt-5.4",
        "description": "质量优先的高阶模型，适合正式成稿。",
    },
    {
        "value": "gpt-5.4-mini",
        "label": "OpenAI · gpt-5.4-mini",
        "description": "更轻量的 5.4 系列，适合快速策划与试跑。",
    },
    {
        "value": "gpt-5-mini",
        "label": "OpenAI · gpt-5-mini",
        "description": "成本更低，适合快速验证。",
    },
    {
        "value": "gpt-5",
        "label": "OpenAI · gpt-5",
        "description": "质量优先时可直接切换。",
    },
    {
        "value": CUSTOM_MODEL_OPTION,
        "label": "自定义模型名",
        "description": "手动输入任意兼容模型 ID。",
    },
]


def build_model_options(default_model: str) -> List[Dict[str, str]]:
    options = [dict(item) for item in MODEL_OPTIONS]
    normalized_default = default_model.strip()
    if not normalized_default:
        return options

    for option in options:
        if option["value"] == normalized_default:
            option["label"] = f"{option['label']}（当前默认）"
            return options

    custom_index = next(
        (index for index, option in enumerate(options) if option["value"] == CUSTOM_MODEL_OPTION),
        len(options),
    )
    options.insert(
        custom_index,
        {
            "value": normalized_default,
            "label": f"当前默认 · {normalized_default}",
            "description": "来自当前 .env 配置的模型名。",
        },
    )
    return options


INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Autonovel Studio</title>
  <style>
    :root {
      --paper: #f6efe5;
      --paper-2: #efe2cf;
      --ink: #13202d;
      --muted: #726659;
      --accent: #b65831;
      --accent-deep: #964726;
      --sage: #6f8277;
      --white: #fffdf8;
      --line: rgba(19, 32, 45, 0.12);
      --shadow: 0 24px 64px rgba(19, 32, 45, 0.08);
      --radius: 24px;
    }

    * {
      box-sizing: border-box;
    }

    html, body {
      margin: 0;
      min-height: 100%;
      background:
        radial-gradient(circle at top left, rgba(182, 88, 49, 0.14), transparent 28%),
        radial-gradient(circle at top right, rgba(111, 130, 119, 0.18), transparent 32%),
        linear-gradient(180deg, #f8f2ea 0%, var(--paper) 100%);
      color: var(--ink);
      font-family: "Avenir Next", "Segoe UI", sans-serif;
    }

    body {
      padding: 0 20px 28px;
    }

    .shell {
      max-width: 1520px;
      margin: 0 auto;
    }

    .hero {
      position: relative;
      overflow: hidden;
      margin: 18px 0 18px;
      padding: 32px 34px 28px;
      border-radius: 30px;
      background:
        linear-gradient(135deg, rgba(255,255,255,0.08), transparent 45%),
        linear-gradient(135deg, #101b26 0%, #1a2a39 55%, #223446 100%);
      color: var(--white);
      box-shadow: var(--shadow);
      animation: rise 700ms ease;
    }

    .hero::after {
      content: "";
      position: absolute;
      inset: auto -5% -60% auto;
      width: 340px;
      height: 340px;
      border-radius: 50%;
      background: radial-gradient(circle, rgba(182, 88, 49, 0.32) 0%, rgba(182, 88, 49, 0) 72%);
      pointer-events: none;
    }

    .hero-top {
      display: flex;
      justify-content: space-between;
      gap: 24px;
      align-items: flex-start;
    }

    .hero h1 {
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      font-size: clamp(2.2rem, 3vw, 3.2rem);
      font-weight: 700;
      letter-spacing: 0.03em;
    }

    .hero p {
      max-width: 720px;
      margin: 10px 0 0;
      color: rgba(255,255,255,0.78);
      font-size: 1rem;
      line-height: 1.7;
    }

    .hero-meta {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 12px;
      margin-top: 26px;
    }

    .hero-pill {
      padding: 12px 14px;
      border-radius: 16px;
      background: rgba(255,255,255,0.08);
      backdrop-filter: blur(6px);
      font-size: 0.96rem;
      line-height: 1.5;
    }

    .hero-actions {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      justify-content: flex-end;
    }

    .button {
      border: none;
      border-radius: 999px;
      padding: 12px 18px;
      font: inherit;
      cursor: pointer;
      transition: transform 180ms ease, background 180ms ease, opacity 180ms ease;
    }

    .button:hover {
      transform: translateY(-1px);
    }

    .button:disabled {
      cursor: not-allowed;
      opacity: 0.55;
      transform: none;
    }

    .button-primary {
      background: var(--accent);
      color: var(--white);
    }

    .button-primary:hover {
      background: var(--accent-deep);
    }

    .button-secondary {
      background: rgba(255,255,255,0.12);
      color: var(--white);
    }

    .button-secondary:hover {
      background: rgba(255,255,255,0.18);
    }

    .button-surface {
      background: rgba(19, 32, 45, 0.08);
      color: var(--ink);
    }

    .button-surface:hover {
      background: rgba(19, 32, 45, 0.14);
    }

    .layout {
      display: grid;
      grid-template-columns: minmax(360px, 470px) minmax(0, 1fr);
      gap: 18px;
      align-items: start;
    }

    .sidebar-stack {
      display: grid;
      gap: 18px;
    }

    .panel {
      background: rgba(255,255,255,0.84);
      border: 1px solid rgba(19, 32, 45, 0.08);
      border-radius: 28px;
      box-shadow: var(--shadow);
      backdrop-filter: blur(6px);
      overflow: hidden;
      animation: rise 700ms ease;
    }

    .panel-head {
      padding: 26px 28px 18px;
      border-bottom: 1px solid var(--line);
      background:
        linear-gradient(180deg, rgba(255,255,255,0.7) 0%, rgba(255,255,255,0) 100%);
    }

    .panel-head h2 {
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      font-size: 1.8rem;
      font-weight: 700;
    }

    .panel-head p {
      margin: 8px 0 0;
      color: var(--muted);
      line-height: 1.65;
    }

    .panel-body {
      padding: 24px 28px 28px;
    }

    .form-grid {
      display: grid;
      gap: 18px;
    }

    .field-row {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
    }

    .field {
      display: grid;
      gap: 8px;
    }

    .field label {
      font-size: 0.92rem;
      font-weight: 700;
      letter-spacing: 0.02em;
    }

    .field small {
      color: var(--muted);
      line-height: 1.5;
    }

    input,
    textarea,
    select {
      width: 100%;
      border: 1px solid rgba(19, 32, 45, 0.12);
      border-radius: 18px;
      background: rgba(255, 253, 248, 0.94);
      padding: 14px 16px;
      font: inherit;
      color: var(--ink);
      transition: border-color 180ms ease, box-shadow 180ms ease, transform 180ms ease;
    }

    input:focus,
    textarea:focus,
    select:focus {
      outline: none;
      border-color: rgba(182, 88, 49, 0.8);
      box-shadow: 0 0 0 4px rgba(182, 88, 49, 0.12);
      transform: translateY(-1px);
    }

    textarea {
      min-height: 120px;
      line-height: 1.7;
      overflow: hidden;
      resize: none;
    }

    .textarea-compact {
      min-height: 72px;
    }

    .textarea-medium {
      min-height: 132px;
    }

    .textarea-large {
      min-height: 184px;
    }

    .field-action {
      display: grid;
      gap: 8px;
      align-content: end;
    }

    .button-block {
      width: 100%;
    }

    .hint-inline {
      display: block;
      color: var(--muted);
      line-height: 1.5;
    }

    .hidden {
      display: none !important;
    }

    .mini-row {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 14px;
    }

    .runtime-row {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 12px;
      align-items: end;
    }

    .toggle {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 14px 16px;
      border-radius: 18px;
      border: 1px solid rgba(19, 32, 45, 0.12);
      background: rgba(255, 253, 248, 0.94);
    }

    .toggle input {
      width: 18px;
      height: 18px;
      margin: 0;
      accent-color: var(--accent);
    }

    .result-meta {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      grid-template-areas:
        "path action"
        "status status";
      gap: 12px;
      align-items: center;
      margin-top: 16px;
    }

    .stream-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-top: 14px;
    }

    .stream-card {
      padding: 12px 14px;
      border-radius: 18px;
      border: 1px solid rgba(19, 32, 45, 0.08);
      background: rgba(255, 253, 248, 0.88);
    }

    .stream-card-label {
      color: var(--muted);
      font-size: 0.86rem;
      line-height: 1.4;
    }

    .stream-card-value {
      margin-top: 6px;
      font-size: 1.06rem;
      font-weight: 700;
      line-height: 1.45;
      word-break: break-word;
    }

    .status-badge {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 8px 14px;
      border-radius: 999px;
      background: rgba(19, 32, 45, 0.08);
      color: var(--ink);
      font-weight: 700;
      grid-area: status;
      justify-self: start;
      max-width: 100%;
      white-space: normal;
      line-height: 1.45;
    }

    .status-badge.running::before,
    .status-badge.done::before,
    .status-badge.error::before,
    .status-badge.idle::before {
      content: "";
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: currentColor;
    }

    .status-badge.running {
      color: var(--accent-deep);
      background: rgba(182, 88, 49, 0.12);
    }

    .status-badge.done {
      color: #2f6b4f;
      background: rgba(47, 107, 79, 0.12);
    }

    .status-badge.error {
      color: #9a2d2d;
      background: rgba(154, 45, 45, 0.12);
    }

    .status-badge.idle {
      color: #5b5b5b;
    }

    .path-chip {
      grid-area: path;
      min-height: 44px;
      display: flex;
      align-items: center;
      padding: 10px 14px;
      border-radius: 16px;
      background: rgba(19, 32, 45, 0.04);
      font-family: Menlo, monospace;
      font-size: 0.9rem;
      line-height: 1.5;
      white-space: normal;
      word-break: break-all;
    }

    #openOutputButton {
      grid-area: action;
    }

    .progress {
      position: relative;
      margin-top: 18px;
      height: 6px;
      border-radius: 999px;
      background: rgba(19, 32, 45, 0.08);
      overflow: hidden;
    }

    .progress::after {
      content: "";
      position: absolute;
      inset: 0 auto 0 0;
      width: 34%;
      border-radius: 999px;
      background: linear-gradient(90deg, var(--accent), #dd8f6d);
      transform: translateX(-140%);
    }

    .progress.running::after {
      animation: loading 1.2s ease-in-out infinite;
    }

    .tabs {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      margin-top: 20px;
    }

    .tab {
      border: none;
      background: transparent;
      color: var(--muted);
      font: inherit;
      font-weight: 700;
      padding: 10px 14px;
      border-radius: 999px;
      cursor: pointer;
      transition: background 180ms ease, color 180ms ease;
    }

    .tab.active {
      background: rgba(182, 88, 49, 0.12);
      color: var(--accent-deep);
    }

    .tab-panel {
      display: none;
      margin-top: 16px;
      min-height: 620px;
      border-radius: 22px;
      border: 1px solid rgba(19, 32, 45, 0.08);
      background:
        linear-gradient(180deg, rgba(255,255,255,0.7) 0%, rgba(255,255,255,0.94) 100%);
      overflow: hidden;
      animation: fade 220ms ease;
    }

    .tab-panel.active {
      display: block;
    }

    pre {
      margin: 0;
      padding: 22px;
      white-space: pre-wrap;
      word-break: break-word;
      line-height: 1.7;
      font-family: "SF Mono", Menlo, monospace;
      font-size: 0.94rem;
      color: var(--ink);
      min-height: 620px;
    }

    .story-state-panel {
      min-height: 620px;
      padding: 22px;
      display: grid;
      gap: 18px;
      align-content: start;
    }

    .story-state-empty {
      color: var(--muted);
      line-height: 1.7;
    }

    .story-state-grid {
      display: grid;
      gap: 14px;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    }

    .story-metric {
      padding: 14px 16px;
      border-radius: 18px;
      border: 1px solid rgba(19, 32, 45, 0.08);
      background: rgba(255, 253, 248, 0.86);
    }

    .story-metric-label {
      color: var(--muted);
      font-size: 0.88rem;
      margin-bottom: 6px;
    }

    .story-metric-value {
      font-size: 1.2rem;
      font-weight: 700;
      line-height: 1.4;
      word-break: break-word;
    }

    .story-section {
      display: grid;
      gap: 12px;
    }

    .story-section h3 {
      margin: 0;
      font-size: 1rem;
      font-weight: 700;
      letter-spacing: 0.02em;
    }

    .story-card-grid {
      display: grid;
      gap: 14px;
      grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    }

    .story-card {
      padding: 16px 18px;
      border-radius: 20px;
      border: 1px solid rgba(19, 32, 45, 0.08);
      background: rgba(255, 253, 248, 0.9);
      display: grid;
      gap: 12px;
    }

    .story-card-head {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      align-items: flex-start;
    }

    .story-card-head h4 {
      margin: 0;
      font-size: 1.05rem;
      line-height: 1.4;
    }

    .story-role {
      color: var(--muted);
      font-size: 0.9rem;
      line-height: 1.5;
      text-align: right;
      max-width: 42%;
      word-break: break-word;
    }

    .story-chip-list {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }

    .story-chip {
      display: inline-flex;
      align-items: center;
      padding: 6px 10px;
      border-radius: 999px;
      background: rgba(182, 88, 49, 0.1);
      color: var(--accent-deep);
      font-size: 0.84rem;
      line-height: 1.4;
      word-break: break-word;
    }

    .story-kv-list {
      display: grid;
      gap: 10px;
    }

    .story-kv {
      display: grid;
      gap: 4px;
      padding-top: 10px;
      border-top: 1px solid rgba(19, 32, 45, 0.08);
    }

    .story-kv:first-child {
      padding-top: 0;
      border-top: none;
    }

    .story-kv-label {
      color: var(--muted);
      font-size: 0.88rem;
    }

    .story-kv-value {
      line-height: 1.7;
      word-break: break-word;
    }

    .story-list {
      margin: 0;
      padding-left: 18px;
      display: grid;
      gap: 8px;
      line-height: 1.6;
    }

    .story-list li {
      word-break: break-word;
    }

    .story-inline-note {
      color: var(--muted);
      font-size: 0.9rem;
      line-height: 1.6;
    }

    .settings-card {
      display: grid;
      gap: 12px;
      padding: 16px;
      border-radius: 20px;
      border: 1px solid rgba(19, 32, 45, 0.08);
      background: rgba(255, 253, 248, 0.9);
    }

    .settings-path-chip {
      min-height: 44px;
      display: flex;
      align-items: center;
      padding: 10px 14px;
      border-radius: 16px;
      background: rgba(19, 32, 45, 0.04);
      font-family: Menlo, monospace;
      font-size: 0.9rem;
      line-height: 1.5;
      word-break: break-all;
    }

    .settings-actions {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }

    .outline-browser {
      min-height: 620px;
      padding: 22px;
      display: grid;
      gap: 16px;
      align-content: start;
    }

    .outline-summary-shell {
      display: grid;
      gap: 10px;
    }

    .outline-stream-note {
      color: var(--muted);
      font-size: 0.92rem;
      line-height: 1.6;
    }

    .outline-summary-panel,
    .outline-detail-panel {
      margin: 0;
      padding: 18px;
      white-space: pre-wrap;
      word-break: break-word;
      line-height: 1.7;
      font-family: "SF Mono", Menlo, monospace;
      font-size: 0.94rem;
      color: var(--ink);
      border-radius: 18px;
      border: 1px solid rgba(19, 32, 45, 0.08);
      background: rgba(255, 253, 248, 0.88);
      overflow: auto;
    }

    .outline-summary-panel {
      min-height: 180px;
      max-height: 260px;
    }

    .outline-detail-layout {
      display: grid;
      grid-template-columns: 280px minmax(0, 1fr);
      gap: 14px;
      min-height: 360px;
    }

    .outline-chapter-list {
      display: grid;
      gap: 10px;
      align-content: start;
    }

    .outline-chapter-button {
      width: 100%;
      text-align: left;
      border: 1px solid rgba(19, 32, 45, 0.08);
      border-radius: 18px;
      background: rgba(255, 253, 248, 0.88);
      color: var(--ink);
      padding: 14px;
      cursor: pointer;
      transition: border-color 180ms ease, transform 180ms ease, background 180ms ease;
    }

    .outline-chapter-button:hover {
      transform: translateY(-1px);
      border-color: rgba(182, 88, 49, 0.35);
      background: rgba(255, 249, 243, 0.96);
    }

    .outline-chapter-button.active {
      border-color: rgba(182, 88, 49, 0.55);
      background: rgba(182, 88, 49, 0.12);
    }

    .outline-chapter-title {
      font-weight: 700;
      line-height: 1.5;
    }

    .outline-chapter-meta {
      margin-top: 6px;
      color: var(--muted);
      font-size: 0.88rem;
      line-height: 1.45;
    }

    .outline-detail-panel {
      min-height: 360px;
    }

    .subtle {
      color: var(--muted);
      font-size: 0.92rem;
      line-height: 1.6;
    }

    @keyframes loading {
      from { transform: translateX(-140%); }
      to { transform: translateX(360%); }
    }

    @keyframes rise {
      from {
        opacity: 0;
        transform: translateY(12px);
      }
      to {
        opacity: 1;
        transform: translateY(0);
      }
    }

    @keyframes fade {
      from { opacity: 0.4; }
      to { opacity: 1; }
    }

    @media (max-width: 1120px) {
      .layout {
        grid-template-columns: 1fr;
      }

      .hero-top,
      .result-meta,
      .field-row,
      .mini-row,
      .runtime-row {
        grid-template-columns: 1fr;
      }

      .stream-grid,
      .outline-detail-layout {
        grid-template-columns: 1fr;
      }

      .hero-actions {
        justify-content: flex-start;
      }

      .hero-meta {
        grid-template-columns: 1fr;
      }

      .settings-actions {
        flex-direction: column;
      }
    }
  </style>
</head>
<body>
  <div class="shell">
    <section class="hero">
      <div class="hero-top">
        <div>
          <h1>AUTONOVEL STUDIO</h1>
          <p>把一个模糊的小说念头，推进成结构清晰的大纲、章节草稿和整稿汇编。先 dry-run 检查链路，再切真实模型拿正式稿，整个流程都在本地 GUI 内完成。</p>
        </div>
        <div class="hero-actions">
          <button class="button button-secondary" id="loadExampleButton" type="button">载入示例</button>
          <button class="button button-secondary" id="importJsonButton" type="button">导入 JSON</button>
          <button class="button button-primary" id="generateButton" type="button">开始生成</button>
          <input type="file" id="jsonFileInput" accept=".json,application/json" hidden />
        </div>
      </div>
      <div class="hero-meta">
        <div class="hero-pill">先出大纲，再逐章扩写，最后合并整稿与运行摘要。</div>
        <div class="hero-pill">默认读取项目根目录 <code>.env</code>，也可在界面里直接填写 API Key。</div>
        <div class="hero-pill">推荐先跑 dry-run，确认题材和字段结构都没问题再上真实模型。</div>
      </div>
    </section>

    <main class="layout">
      <div class="sidebar-stack">
        <section class="panel">
          <div class="panel-head">
            <h2>创作输入</h2>
            <p>把故事 premise 讲清楚，再决定受众、风格和章节规模。模型、密钥、项目接管等运行层配置放到单独的“系统设置”里。</p>
          </div>
          <div class="panel-body">
            <form class="form-grid" id="generationForm">
            <div class="field-row">
              <div class="field">
                <label for="novelType">小说类型</label>
                <small>先选大方向，再按这个类型随机刷新更合理的一套立项信息。</small>
                <select id="novelType"></select>
              </div>
              <div class="field field-action">
                <label for="randomIdeaButton">灵感生成</label>
                <small id="randomIdeaHint" class="hint-inline">可多点几次，挑到满意的内容后再正式生成。</small>
                <button class="button button-surface button-block" id="randomIdeaButton" type="button">随机生成灵感包</button>
              </div>
            </div>
            <div class="field">
              <label for="premise">Premise</label>
              <small>一句话讲清主角、异常和最值得追更的矛盾。</small>
              <textarea id="premise" class="auto-resize textarea-large" data-min-height="184" required></textarea>
            </div>
            <div class="field-row">
              <div class="field">
                <label for="setting">背景设定</label>
                <textarea id="setting" class="auto-resize textarea-medium" data-min-height="132"></textarea>
              </div>
              <div class="field">
                <label for="coreHook">核心爆点</label>
                <textarea id="coreHook" class="auto-resize textarea-medium" data-min-height="132"></textarea>
              </div>
            </div>
            <div class="field-row">
              <div class="field">
                <label for="genre">题材标签</label>
                <textarea id="genre" class="auto-resize textarea-compact" data-min-height="72"></textarea>
              </div>
              <div class="field">
                <label for="targetReader">目标读者</label>
                <textarea id="targetReader" class="auto-resize textarea-compact" data-min-height="72"></textarea>
              </div>
            </div>
            <div class="field-row">
              <div class="field">
                <label for="tone">整体氛围</label>
                <textarea id="tone" class="auto-resize textarea-compact" data-min-height="72"></textarea>
              </div>
              <div class="field">
                <label for="writingStyle">写作风格</label>
                <textarea id="writingStyle" class="auto-resize textarea-compact" data-min-height="72"></textarea>
              </div>
            </div>
            <div class="mini-row">
              <div class="field">
                <label for="chapterCount">章节数</label>
                <input id="chapterCount" type="number" min="1" step="1" />
              </div>
              <div class="field">
                <label for="targetChars">单章目标字数</label>
                <input id="targetChars" type="number" min="400" step="100" />
              </div>
              <div class="field">
                <label for="language">语言</label>
                <input id="language" type="text" />
              </div>
            </div>
            <div class="field-row">
              <div class="field">
                <label for="mustInclude">必须包含</label>
                <small>一行一个硬要求。</small>
                <textarea id="mustInclude" class="auto-resize textarea-large" data-min-height="184"></textarea>
              </div>
              <div class="field">
                <label for="avoid">明确避免</label>
                <small>一行一个禁区。</small>
                <textarea id="avoid" class="auto-resize textarea-large" data-min-height="184"></textarea>
              </div>
            </div>
            </form>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head">
            <h2>系统设置</h2>
            <p>把模型、API Key、已有项目接管和运行模式放在一处，避免和创作内容混在一起。</p>
          </div>
          <div class="panel-body">
            <div class="form-grid">
              <div class="field-row">
                <div class="field">
                  <label for="modelPreset">模型</label>
                  <small>可直接切换预设；如果要换成别的模型，选“自定义模型名”后手动填写。</small>
                  <select id="modelPreset"></select>
                  <input id="modelCustom" class="hidden" type="text" placeholder="输入任意模型名，例如 mimo-v2-flash" />
                </div>
                <div class="field">
                  <label for="apiKey">OpenAI API Key</label>
                  <input id="apiKey" type="password" placeholder="可留空，优先读 .env" />
                  <small id="apiKeyHint">可留空，优先读取 .env 中的 Key。</small>
                </div>
              </div>
              <div class="field">
                <label>已有项目接管</label>
                <small id="resumeHint">默认按新项目生成；如需接管已有项目，直接选择项目文件夹。</small>
                <div class="settings-card">
                  <div class="settings-path-chip" id="projectPathChip">当前按新项目生成</div>
                  <div class="settings-actions">
                    <button class="button button-surface" id="pickProjectButton" type="button">选择项目文件夹</button>
                    <button class="button button-surface" id="clearProjectButton" type="button">清除已导入项目</button>
                  </div>
                </div>
              </div>
              <div class="field hidden" id="projectModeField">
                <label for="projectMode">已有项目处理方式</label>
                <small id="projectModeHint">识别到已有结构后，可选择续写现有章节，或先备份旧稿再从第 1 章重写。</small>
                <select id="projectMode">
                  <option value="resume">续写现有项目</option>
                  <option value="rewrite">从第 1 章重写（先备份旧稿）</option>
                </select>
              </div>
              <div class="field">
                <label>运行模式</label>
                <label class="toggle">
                  <input id="dryRun" type="checkbox" />
                  <span>dry-run 离线演示</span>
                </label>
              </div>
            </div>
          </div>
        </section>
      </div>

      <section class="panel">
        <div class="panel-head">
          <h2>生成结果</h2>
          <p>生成期间会实时轮询日志，并把总纲、章节细纲、正文预览和状态账本按当前进度持续刷新。你也可以一键打开当前输出目录。</p>
          <div class="result-meta">
            <div class="path-chip" id="outputPath">尚未生成</div>
            <div class="status-badge idle" id="statusBadge">待机</div>
            <button class="button button-surface" id="openOutputButton" type="button" disabled>打开输出目录</button>
          </div>
          <div class="progress" id="progressBar"></div>
          <div class="subtle" id="statusText" style="margin-top: 10px;">等待开始。</div>
          <div class="stream-grid" id="streamMetrics">
            <article class="stream-card"><div class="stream-card-label">总章节</div><div class="stream-card-value">待生成</div></article>
            <article class="stream-card"><div class="stream-card-label">已写正文</div><div class="stream-card-value">0</div></article>
            <article class="stream-card"><div class="stream-card-label">已出细纲</div><div class="stream-card-value">0</div></article>
            <article class="stream-card"><div class="stream-card-label">最新进度</div><div class="stream-card-value">等待开始</div></article>
          </div>
          <div class="tabs" id="tabs">
            <button class="tab active" data-tab="logs" type="button">运行日志</button>
            <button class="tab" data-tab="outline" type="button">总纲 / 细纲</button>
            <button class="tab" data-tab="novel" type="button">正文流预览</button>
            <button class="tab" data-tab="story-state" type="button">状态账本</button>
            <button class="tab" data-tab="manifest" type="button">运行摘要</button>
          </div>
        </div>
        <div class="panel-body" style="padding-top: 0;">
          <div class="tab-panel active" data-panel="logs"><pre id="logsPanel">Autonovel Studio 已就绪。</pre></div>
          <div class="tab-panel" data-panel="outline">
            <div class="outline-browser">
              <section class="outline-summary-shell">
                <div class="outline-stream-note" id="outlineStreamNote">总纲生成后，会在这里实时显示概览；细纲生成后，可点击章节查看对应细纲。</div>
                <pre class="outline-summary-panel" id="outlineSummaryPanel">生成后会在这里看到总纲概览。</pre>
              </section>
              <section class="outline-detail-layout">
                <div class="outline-chapter-list" id="outlineChapterList">
                  <div class="story-inline-note">章节生成后会在这里出现可点击的章节列表。</div>
                </div>
                <pre class="outline-detail-panel" id="outlineDetailPanel">点击左侧章节后，这里会显示对应的细分大纲。</pre>
              </section>
            </div>
          </div>
          <div class="tab-panel" data-panel="novel"><pre id="novelPanel">生成后会在这里看到整稿。</pre></div>
          <div class="tab-panel" data-panel="story-state"><div class="story-state-panel" id="storyStatePanel">生成后会在这里看到角色修炼、物品库存和悬念账本。</div></div>
          <div class="tab-panel" data-panel="manifest"><pre id="manifestPanel">生成后会在这里看到本次运行的摘要信息。</pre></div>
        </div>
      </section>
    </main>
  </div>

  <script>
    const state = {
      currentJobId: null,
      pollingTimer: null,
      running: false,
      randomizing: false,
      lastLogSignature: "",
      currentRunDir: null,
      defaultOutputDir: "",
      importedProjectDir: null,
      selectedOutlineChapter: null,
    };

    const elements = {
      form: document.getElementById("generationForm"),
      novelType: document.getElementById("novelType"),
      randomIdeaButton: document.getElementById("randomIdeaButton"),
      randomIdeaHint: document.getElementById("randomIdeaHint"),
      premise: document.getElementById("premise"),
      setting: document.getElementById("setting"),
      coreHook: document.getElementById("coreHook"),
      genre: document.getElementById("genre"),
      targetReader: document.getElementById("targetReader"),
      tone: document.getElementById("tone"),
      writingStyle: document.getElementById("writingStyle"),
      chapterCount: document.getElementById("chapterCount"),
      targetChars: document.getElementById("targetChars"),
      language: document.getElementById("language"),
      mustInclude: document.getElementById("mustInclude"),
      avoid: document.getElementById("avoid"),
      modelPreset: document.getElementById("modelPreset"),
      modelCustom: document.getElementById("modelCustom"),
      apiKey: document.getElementById("apiKey"),
      apiKeyHint: document.getElementById("apiKeyHint"),
      pickProjectButton: document.getElementById("pickProjectButton"),
      clearProjectButton: document.getElementById("clearProjectButton"),
      resumeHint: document.getElementById("resumeHint"),
      projectPathChip: document.getElementById("projectPathChip"),
      projectModeField: document.getElementById("projectModeField"),
      projectMode: document.getElementById("projectMode"),
      projectModeHint: document.getElementById("projectModeHint"),
      dryRun: document.getElementById("dryRun"),
      loadExampleButton: document.getElementById("loadExampleButton"),
      importJsonButton: document.getElementById("importJsonButton"),
      jsonFileInput: document.getElementById("jsonFileInput"),
      generateButton: document.getElementById("generateButton"),
      openOutputButton: document.getElementById("openOutputButton"),
      outputPath: document.getElementById("outputPath"),
      statusBadge: document.getElementById("statusBadge"),
      statusText: document.getElementById("statusText"),
      progressBar: document.getElementById("progressBar"),
      streamMetrics: document.getElementById("streamMetrics"),
      logsPanel: document.getElementById("logsPanel"),
      outlineSummaryPanel: document.getElementById("outlineSummaryPanel"),
      outlineStreamNote: document.getElementById("outlineStreamNote"),
      outlineChapterList: document.getElementById("outlineChapterList"),
      outlineDetailPanel: document.getElementById("outlineDetailPanel"),
      novelPanel: document.getElementById("novelPanel"),
      storyStatePanel: document.getElementById("storyStatePanel"),
      manifestPanel: document.getElementById("manifestPanel"),
    };

    async function fetchJson(url, options = {}) {
      const response = await fetch(url, {
        headers: { "Content-Type": "application/json" },
        ...options,
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.error || "请求失败");
      }
      return payload;
    }

    function splitLines(text) {
      return text
        .split(/\\r?\\n/)
        .map((line) => line.trim())
        .filter(Boolean);
    }

    function autoResizeTextarea(textarea) {
      const minHeight = Number(textarea.dataset.minHeight || textarea.scrollHeight || 72);
      textarea.style.height = "auto";
      textarea.style.height = `${Math.max(textarea.scrollHeight, minHeight)}px`;
    }

    function refreshAutoResize() {
      document.querySelectorAll("textarea.auto-resize").forEach((textarea) => {
        autoResizeTextarea(textarea);
      });
    }

    function populateNovelTypes(types, selectedValue) {
      const options = Array.isArray(types) && types.length
        ? types
        : [{ value: "都市悬疑", label: "都市悬疑", description: "" }];
      elements.novelType.innerHTML = "";
      options.forEach((item) => {
        const option = document.createElement("option");
        option.value = item.value;
        option.textContent = item.label;
        if (item.description) {
          option.title = item.description;
        }
        elements.novelType.appendChild(option);
      });
      const nextValue = options.some((item) => item.value === selectedValue)
        ? selectedValue
        : options[0].value;
      elements.novelType.value = nextValue;
    }

    function populateModelOptions(options, selectedValue) {
      const modelOptions = Array.isArray(options) && options.length
        ? options
        : [
            { value: "mimo-v2-flash", label: "小米 MiMo · mimo-v2-flash", description: "" },
            { value: "mimo-v2-pro", label: "小米 MiMo · mimo-v2-pro", description: "" },
            { value: "gpt-5.4", label: "OpenAI · gpt-5.4", description: "" },
            { value: "gpt-5.4-mini", label: "OpenAI · gpt-5.4-mini", description: "" },
            { value: "gpt-5", label: "OpenAI · gpt-5", description: "" },
            { value: "gpt-5-mini", label: "OpenAI · gpt-5-mini", description: "" },
            { value: "__custom__", label: "自定义模型名", description: "" },
          ];
      elements.modelPreset.innerHTML = "";
      modelOptions.forEach((item) => {
        const option = document.createElement("option");
        option.value = item.value;
        option.textContent = item.label;
        if (item.description) {
          option.title = item.description;
        }
        elements.modelPreset.appendChild(option);
      });
      setModelValue(selectedValue || modelOptions[0].value);
    }

    function syncModelInputVisibility() {
      const useCustom = elements.modelPreset.value === "__custom__";
      elements.modelCustom.classList.toggle("hidden", !useCustom);
      elements.modelCustom.disabled = !useCustom;
      syncControlState();
    }

    function setModelValue(value) {
      const nextValue = (value || "").trim();
      const presetValues = [...elements.modelPreset.options].map((option) => option.value);
      if (nextValue && presetValues.includes(nextValue) && nextValue !== "__custom__") {
        elements.modelPreset.value = nextValue;
        elements.modelCustom.value = "";
      } else if (nextValue) {
        if (presetValues.includes("__custom__")) {
          elements.modelPreset.value = "__custom__";
        }
        elements.modelCustom.value = nextValue;
      } else {
        elements.modelPreset.value = presetValues[0] || "__custom__";
        elements.modelCustom.value = "";
      }
      syncModelInputVisibility();
    }

    function getSelectedModel() {
      if (elements.modelPreset.value === "__custom__") {
        return elements.modelCustom.value.trim();
      }
      return elements.modelPreset.value.trim();
    }

    function setFormValues(data) {
      const selectedType = data.novel_type || data.genre || "";
      if (selectedType && [...elements.novelType.options].some((option) => option.value === selectedType)) {
        elements.novelType.value = selectedType;
      }
      elements.premise.value = data.premise || "";
      elements.setting.value = data.setting || "";
      elements.coreHook.value = data.core_hook || "";
      elements.genre.value = data.genre || elements.novelType.value || "都市悬疑";
      elements.targetReader.value = data.target_reader || "18-35 岁喜欢强剧情网文的读者";
      elements.tone.value = data.tone || "悬疑、克制、强反转";
      elements.writingStyle.value = data.writing_style || "中文网文风格，镜头感强，对话利落";
      elements.chapterCount.value = data.chapter_count || 6;
      elements.targetChars.value = data.target_chars_per_chapter || 1800;
      elements.language.value = data.language || "zh-CN";
      elements.mustInclude.value = (data.must_include || []).join("\\n");
      elements.avoid.value = (data.avoid || []).join("\\n");
      if (data.model) {
        setModelValue(data.model);
      }
      refreshAutoResize();
    }

    function collectPayload() {
      return {
        request: {
          novel_type: elements.novelType.value.trim(),
          premise: elements.premise.value.trim(),
          setting: elements.setting.value.trim(),
          core_hook: elements.coreHook.value.trim(),
          genre: elements.genre.value.trim() || elements.novelType.value.trim(),
          target_reader: elements.targetReader.value.trim(),
          tone: elements.tone.value.trim(),
          writing_style: elements.writingStyle.value.trim(),
          chapter_count: Number(elements.chapterCount.value),
          target_chars_per_chapter: Number(elements.targetChars.value),
          language: elements.language.value.trim(),
          must_include: splitLines(elements.mustInclude.value),
          avoid: splitLines(elements.avoid.value),
        },
        options: {
          model: getSelectedModel() || null,
          api_key: elements.apiKey.value.trim() || null,
          resume_from: state.importedProjectDir || null,
          project_mode: state.importedProjectDir
            ? (elements.projectMode.value.trim() || "resume")
            : null,
          output_dir: state.defaultOutputDir || null,
          dry_run: elements.dryRun.checked,
        },
      };
    }

    function setStatus(kind, text) {
      elements.statusBadge.className = `status-badge ${kind}`;
      elements.statusBadge.textContent = text;
      elements.statusText.textContent = text;
      elements.progressBar.classList.toggle("running", kind === "running");
    }

    function clearPreview() {
      state.selectedOutlineChapter = null;
      elements.outlineSummaryPanel.textContent = "生成后会在这里看到总纲概览。";
      elements.outlineChapterList.innerHTML = '<div class="story-inline-note">章节生成后会在这里出现可点击的章节列表。</div>';
      elements.outlineDetailPanel.textContent = "点击左侧章节后，这里会显示对应的细分大纲。";
      elements.outlineStreamNote.textContent = "总纲生成后，会在这里实时显示概览；细纲生成后，可点击章节查看对应细纲。";
      elements.novelPanel.textContent = "生成后会在这里看到整稿。";
      renderStreamMetrics({});
      renderStoryState({});
      elements.manifestPanel.textContent = "生成后会在这里看到本次运行的摘要信息。";
      elements.logsPanel.textContent = "准备开始生成。";
      elements.outputPath.textContent = "生成中...";
      elements.openOutputButton.disabled = true;
    }

    function syncControlState() {
      const locked = state.running || state.randomizing;
      elements.generateButton.disabled = locked;
      elements.loadExampleButton.disabled = locked;
      elements.importJsonButton.disabled = locked;
      elements.pickProjectButton.disabled = locked;
      elements.clearProjectButton.disabled = locked || !state.importedProjectDir;
      elements.jsonFileInput.disabled = locked;
      elements.randomIdeaButton.disabled = locked;
      elements.novelType.disabled = locked;
      elements.modelPreset.disabled = locked;
      elements.modelCustom.disabled = locked || elements.modelPreset.value !== "__custom__";
      elements.apiKey.disabled = locked;
      elements.projectMode.disabled = locked || elements.projectModeField.classList.contains("hidden");
      elements.dryRun.disabled = locked;
    }

    function setRunning(running) {
      state.running = running;
      syncControlState();
    }

    function setRandomizing(randomizing) {
      state.randomizing = randomizing;
      syncControlState();
    }

    function resetImportedProjectState() {
      state.importedProjectDir = null;
      state.selectedOutlineChapter = null;
      elements.projectModeField.classList.add("hidden");
      elements.projectMode.value = "resume";
      elements.projectModeHint.textContent = "识别到已有结构后，可选择续写现有章节，或先备份旧稿再从第 1 章重写。";
      elements.projectPathChip.textContent = "当前按新项目生成";
      syncControlState();
    }

    function applyImportedProjectState(project) {
      state.importedProjectDir = project.run_dir || state.importedProjectDir;
      elements.projectModeField.classList.remove("hidden");
      elements.projectMode.value = project.default_mode || "resume";
      elements.projectModeHint.textContent = `已识别完成 ${project.completed_chapters || 0}/${project.existing_target_chapters || 0} 章。选择“重写”会先把旧稿备份到 .rewrite-backups/时间戳/，再从第 1 章重生成。`;
      elements.projectPathChip.textContent = state.importedProjectDir || "已导入项目";
      syncControlState();
    }

    function activateTab(tabName) {
      document.querySelectorAll(".tab").forEach((tab) => {
        tab.classList.toggle("active", tab.dataset.tab === tabName);
      });
      document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.dataset.panel === tabName);
      });
    }

    async function loadBootstrap() {
      const payload = await fetchJson("/api/bootstrap");
      populateNovelTypes(
        payload.novel_types,
        payload.defaults.default_novel_type || payload.example.novel_type || payload.example.genre || "都市悬疑",
      );
      populateModelOptions(payload.model_options, payload.defaults.model || "mimo-v2-flash");
      setFormValues(payload.example);
      setModelValue(payload.defaults.model || "mimo-v2-flash");
      state.defaultOutputDir = payload.defaults.output_dir || "./outputs";
      elements.apiKeyHint.textContent = payload.defaults.has_api_key
        ? "已检测到 .env 中的 Key，出于安全原因这里不回显。"
        : "可留空，优先读取 .env 中的 Key。";
      elements.randomIdeaHint.textContent = "可多点几次，挑到满意的内容后再正式生成。";
      resetImportedProjectState();
      elements.resumeHint.textContent = "默认按新项目生成；也可以直接选择项目文件夹后自动导入。";
      refreshAutoResize();
      elements.logsPanel.textContent += "\\n已载入示例需求。";
      setStatus("idle", "已载入示例配置");
    }

    async function startGeneration() {
      const payload = collectPayload();
      if (!payload.request.premise && !state.importedProjectDir) {
        alert("请先填写 premise。");
        return;
      }
      clearPreview();
      state.lastLogSignature = "";
      setRunning(true);
      setStatus("running", "正在创建任务...");
      try {
        const response = await fetchJson("/api/jobs", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        state.currentJobId = response.job.id;
        renderJob(response.job);
        startPolling();
      } catch (error) {
        setRunning(false);
        setStatus("error", error.message);
        elements.logsPanel.textContent += `\\n创建任务失败：${error.message}`;
      }
    }

    async function importProjectDirectory(projectDir = state.importedProjectDir) {
      if (!projectDir) {
        alert("请先选择要导入的项目目录。");
        return;
      }
      setStatus("running", "正在读取项目目录...");
      try {
        const response = await fetchJson("/api/project-import", {
          method: "POST",
          body: JSON.stringify({ project_dir: projectDir }),
        });
        const project = response.project || {};
        setFormValues(project.request || {});
        state.importedProjectDir = project.run_dir || projectDir;
        applyImportedProjectState(project);
        elements.resumeHint.textContent = `已识别 ${project.completed_chapters || 0}/${project.existing_target_chapters || 0} 章。当前模式：${elements.projectMode.value === "rewrite" ? "重写" : "续写"}。`;
        elements.logsPanel.textContent += `\\n已导入项目目录：${project.run_dir || projectDir}\\n已识别完成 ${project.completed_chapters || 0}/${project.existing_target_chapters || 0} 章。`;
        elements.outputPath.textContent = project.run_dir || projectDir;
        refreshAutoResize();
        setStatus("idle", "已导入续写项目");
      } catch (error) {
        resetImportedProjectState();
        setStatus("error", error.message);
        elements.logsPanel.textContent += `\\n项目导入失败：${error.message}`;
      }
    }

    async function pickProjectDirectory() {
      setStatus("running", "正在打开文件夹选择器...");
      try {
        const response = await fetchJson("/api/pick-directory", {
          method: "POST",
          body: JSON.stringify({ purpose: "project-import" }),
        });
        if (!response.directory) {
          setStatus("idle", "已取消选择");
          return;
        }
        state.importedProjectDir = response.directory;
        elements.projectPathChip.textContent = response.directory;
        await importProjectDirectory(response.directory);
      } catch (error) {
        setStatus("error", error.message);
        elements.logsPanel.textContent += `\\n打开文件夹选择器失败：${error.message}`;
      }
    }

    function clearImportedProject() {
      resetImportedProjectState();
      elements.resumeHint.textContent = "已清除已有项目，当前按新项目生成。";
      elements.logsPanel.textContent += "\\n已清除已导入项目。";
      setStatus("idle", "已切回新项目模式");
    }

    async function randomizeIdeaPack() {
      if (!elements.novelType.value.trim()) {
        alert("请先选择小说类型。");
        return;
      }
      setRandomizing(true);
      setStatus("running", "正在生成随机灵感包...");
      try {
        const response = await fetchJson("/api/idea-pack", {
          method: "POST",
          body: JSON.stringify({
            novel_type: elements.novelType.value.trim(),
            options: {
              model: getSelectedModel() || null,
              api_key: elements.apiKey.value.trim() || null,
              output_dir: state.defaultOutputDir || null,
            },
          }),
        });
        setFormValues(response.idea_pack || {});
        elements.randomIdeaHint.textContent = response.source === "model"
          ? `已用当前模型生成一套灵感包，并保存到本地：${response.saved_json_path || ""}`
          : `当前使用本地模板生成灵感包，并保存到本地：${response.saved_json_path || ""}`;
        elements.logsPanel.textContent += response.source === "model"
          ? `\\n已按“${elements.novelType.value}”随机生成一套模型灵感包。\\n已保存 JSON：${response.saved_json_path}\\n已保存 Markdown：${response.saved_markdown_path}`
          : `\\n已按“${elements.novelType.value}”随机生成一套本地灵感包。\\n已保存 JSON：${response.saved_json_path}\\n已保存 Markdown：${response.saved_markdown_path}`;
        setStatus("idle", response.source === "model" ? "灵感包已生成（模型）" : "灵感包已生成（本地模板）");
      } catch (error) {
        setStatus("error", error.message);
        elements.logsPanel.textContent += `\\n灵感包生成失败：${error.message}`;
      } finally {
        setRandomizing(false);
      }
    }

    function startPolling() {
      stopPolling();
      const poll = async () => {
        if (!state.currentJobId) {
          return;
        }
        try {
          const response = await fetchJson(`/api/jobs/${state.currentJobId}`);
          renderJob(response.job);
          if (response.job.status === "running" || response.job.status === "queued") {
            state.pollingTimer = window.setTimeout(poll, 900);
          } else {
            setRunning(false);
          }
        } catch (error) {
          setRunning(false);
          setStatus("error", error.message);
          elements.logsPanel.textContent += `\\n轮询失败：${error.message}`;
        }
      };
      poll();
    }

    function stopPolling() {
      if (state.pollingTimer) {
        window.clearTimeout(state.pollingTimer);
        state.pollingTimer = null;
      }
    }

    function escapeHtml(value) {
      return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/\"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function safeText(value, fallback = "未记录") {
      const text = String(value ?? "").trim();
      return text ? escapeHtml(text) : fallback;
    }

    function renderPlainList(items, emptyText = "暂无记录。") {
      if (!Array.isArray(items) || items.length === 0) {
        return `<div class="story-inline-note">${escapeHtml(emptyText)}</div>`;
      }
      return `
        <ul class="story-list">
          ${items.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}
        </ul>
      `;
    }

    function renderChipList(items, emptyText = "暂无") {
      if (!Array.isArray(items) || items.length === 0) {
        return `<div class="story-inline-note">${escapeHtml(emptyText)}</div>`;
      }
      return `
        <div class="story-chip-list">
          ${items.map((item) => `<span class="story-chip">${escapeHtml(item)}</span>`).join("")}
        </div>
      `;
    }

    function renderRelationshipList(relationships) {
      const entries = relationships && typeof relationships === "object"
        ? Object.entries(relationships)
        : [];
      if (!entries.length) {
        return `<div class="story-inline-note">暂无关系变化。</div>`;
      }
      return `
        <ul class="story-list">
          ${entries.map(([name, relation]) => {
            const status = safeText(relation?.status || "", "未标记");
            const note = safeText(relation?.note || "", "暂无说明");
            const updatedAt = Number(relation?.updated_at || 0);
            const suffix = updatedAt > 0 ? `，更新于第 ${updatedAt} 章` : "";
            return `<li><strong>${escapeHtml(name)}</strong> · ${status}${escapeHtml(suffix)}<br /><span class="story-inline-note">${note}</span></li>`;
          }).join("")}
        </ul>
      `;
    }

    function renderInventoryList(items) {
      const entries = items && typeof items === "object" ? Object.values(items) : [];
      if (!entries.length) {
        return `<div class="story-inline-note">暂无物品账本。</div>`;
      }
      return `
        <ul class="story-list">
          ${entries.map((item) => {
            const quantity = safeText(item?.quantity_text || "", "数量未记录");
            const note = safeText(item?.note || "", "暂无补充说明");
            const updatedAt = Number(item?.updated_at || 0);
            const suffix = updatedAt > 0 ? `，更新于第 ${updatedAt} 章` : "";
            return `<li><strong>${safeText(item?.item_name || "", "未命名物品")}</strong> · ${quantity}${escapeHtml(suffix)}<br /><span class="story-inline-note">${note}</span></li>`;
          }).join("")}
        </ul>
      `;
    }

    function renderCharacterCard(character) {
      const statuses = Array.isArray(character?.statuses) ? character.statuses : [];
      return `
        <article class="story-card">
          <div class="story-card-head">
            <h4>${safeText(character?.name || "", "未命名角色")}</h4>
            <div class="story-role">${safeText(character?.role || "", "角色定位未记录")}</div>
          </div>
          ${renderChipList([
            character?.cultivation_level ? `修炼：${character.cultivation_level}` : "",
            character?.location ? `地点：${character.location}` : "",
            statuses.length ? `状态 ${statuses.length} 项` : "",
            character?.inventory && Object.keys(character.inventory).length ? `物品 ${Object.keys(character.inventory).length} 项` : "",
          ].filter(Boolean), "暂无关键标签。")}
          <div class="story-kv-list">
            <div class="story-kv">
              <div class="story-kv-label">目标</div>
              <div class="story-kv-value">${safeText(character?.goal || "", "未记录")}</div>
            </div>
            <div class="story-kv">
              <div class="story-kv-label">弧光</div>
              <div class="story-kv-value">${safeText(character?.arc || "", "未记录")}</div>
            </div>
            <div class="story-kv">
              <div class="story-kv-label">修炼进度</div>
              <div class="story-kv-value">${safeText(character?.cultivation_level || "", "未记录")}</div>
              <div class="story-inline-note">${safeText(character?.cultivation_note || "", "暂无进度说明")}</div>
            </div>
            <div class="story-kv">
              <div class="story-kv-label">状态</div>
              <div class="story-kv-value">${renderChipList(statuses, "暂无状态变化。")}</div>
            </div>
            <div class="story-kv">
              <div class="story-kv-label">关系账本</div>
              <div class="story-kv-value">${renderRelationshipList(character?.relationships)}</div>
            </div>
            <div class="story-kv">
              <div class="story-kv-label">物品账本</div>
              <div class="story-kv-value">${renderInventoryList(character?.inventory)}</div>
            </div>
            <div class="story-kv">
              <div class="story-kv-label">角色备注</div>
              <div class="story-kv-value">${renderPlainList(character?.notes, "暂无额外备注。")}</div>
            </div>
          </div>
        </article>
      `;
    }

    function renderStoryState(storyState) {
      const stateData = storyState && typeof storyState === "object" ? storyState : {};
      const characters = stateData.characters && typeof stateData.characters === "object"
        ? Object.values(stateData.characters)
        : [];
      const sharedItems = stateData.shared_items && typeof stateData.shared_items === "object"
        ? Object.values(stateData.shared_items)
        : [];
      const facts = Array.isArray(stateData.facts) ? stateData.facts : [];
      const openThreads = Array.isArray(stateData.open_threads) ? stateData.open_threads : [];
      const resolvedThreads = Array.isArray(stateData.resolved_threads) ? stateData.resolved_threads : [];
      const history = Array.isArray(stateData.history) ? stateData.history : [];

      if (
        !stateData.title &&
        characters.length === 0 &&
        sharedItems.length === 0 &&
        facts.length === 0 &&
        openThreads.length === 0 &&
        resolvedThreads.length === 0
      ) {
        elements.storyStatePanel.innerHTML = `
          <div class="story-state-empty">生成后会在这里看到角色修炼、物品库存和悬念账本。</div>
        `;
        return;
      }

      const metrics = [
        { label: "作品标题", value: stateData.title || "未记录" },
        { label: "题材", value: stateData.genre || "未记录" },
        { label: "已确认章节", value: String(Number(stateData.last_chapter || 0)) },
        { label: "角色数量", value: String(characters.length) },
        { label: "共享物品", value: String(sharedItems.length) },
        { label: "待回收悬念", value: String(openThreads.length) },
      ];

      const historyItems = history.length
        ? history.map((entry) => {
            const chapterNumber = Number(entry?.chapter_number || 0);
            const characterUpdates = Number(entry?.character_updates || 0);
            const itemUpdates = Number(entry?.shared_item_updates || 0);
            return `第 ${chapterNumber} 章：角色更新 ${characterUpdates} 项，共享物品更新 ${itemUpdates} 项`;
          })
        : [];

      elements.storyStatePanel.innerHTML = `
        <section class="story-section">
          <div class="story-state-grid">
            ${metrics.map((metric) => `
              <article class="story-metric">
                <div class="story-metric-label">${escapeHtml(metric.label)}</div>
                <div class="story-metric-value">${escapeHtml(metric.value)}</div>
              </article>
            `).join("")}
          </div>
        </section>
        <section class="story-section">
          <h3>角色状态</h3>
          <div class="story-card-grid">
            ${characters.length
              ? characters.map((character) => renderCharacterCard(character)).join("")
              : '<div class="story-inline-note">当前还没有提取出角色状态。</div>'}
          </div>
        </section>
        <section class="story-section">
          <h3>共享物品账本</h3>
          ${renderInventoryList(stateData.shared_items)}
        </section>
        <section class="story-section">
          <h3>世界事实</h3>
          ${renderPlainList(facts, "暂无已确认事实。")}
        </section>
        <section class="story-section">
          <h3>待回收悬念</h3>
          ${renderPlainList(openThreads, "暂无待回收悬念。")}
        </section>
        <section class="story-section">
          <h3>已兑现线索</h3>
          ${renderPlainList(resolvedThreads, "暂无已兑现线索。")}
        </section>
        <section class="story-section">
          <h3>状态变更历史</h3>
          ${renderPlainList(historyItems, "暂无状态变更历史。")}
        </section>
      `;
    }

    function renderStreamMetrics(stream) {
      const data = stream && typeof stream === "object" ? stream : {};
      const cards = [
        {
          label: "总章节",
          value: Number(data.target_chapters || 0) > 0 ? String(data.target_chapters) : "待生成",
        },
        {
          label: "已写正文",
          value: String(Number(data.completed_chapters || 0)),
        },
        {
          label: "已出细纲",
          value: String(Number(data.detail_ready_chapters || 0)),
        },
        {
          label: "最新进度",
          value: data.latest_completed_chapter
            ? `第 ${data.latest_completed_chapter} 章${data.latest_completed_title ? ` · ${data.latest_completed_title}` : ""}`
            : (data.outline_ready ? "总纲已生成" : "等待开始"),
        },
      ];
      elements.streamMetrics.innerHTML = cards.map((card) => `
        <article class="stream-card">
          <div class="stream-card-label">${escapeHtml(card.label)}</div>
          <div class="stream-card-value">${escapeHtml(card.value)}</div>
        </article>
      `).join("");
    }

    function buildOutlineSummaryText(outlineData, stream) {
      if (!outlineData || typeof outlineData !== "object" || !outlineData.title) {
        if (stream && stream.outline_ready) {
          return "总纲已生成，正在整理展示内容。";
        }
        return "生成后会在这里看到总纲概览。";
      }

      const lines = [
        `# ${outlineData.title || "未命名作品"}`,
        "",
        "## 一句话卖点",
        outlineData.one_liner || "未记录",
        "",
        "## 卖点",
      ];
      (outlineData.selling_points || []).forEach((item) => lines.push(`- ${item}`));
      lines.push("", "## 世界观规则");
      (outlineData.world_bible || []).forEach((item) => lines.push(`- ${item}`));
      lines.push("", "## 写作规则");
      (outlineData.style_rules || []).forEach((item) => lines.push(`- ${item}`));
      lines.push("", "## 章节状态");
      lines.push(`- 计划章节：${Number(stream?.target_chapters || (outlineData.chapter_outline || []).length || 0)}`);
      lines.push(`- 已生成细纲：${Number(stream?.detail_ready_chapters || 0)}`);
      lines.push(`- 已写正文：${Number(stream?.completed_chapters || 0)}`);
      return lines.join("\n").trim();
    }

    function renderOutlineExplorer(outlineData, chapterDetails, stream) {
      const data = outlineData && typeof outlineData === "object" ? outlineData : {};
      const chapters = Array.isArray(data.chapter_outline) ? data.chapter_outline : [];
      const detailMap = chapterDetails && typeof chapterDetails === "object" ? chapterDetails : {};
      const availableDetails = chapters.filter((chapter) => detailMap[String(chapter.chapter_number)]);

      elements.outlineSummaryPanel.textContent = buildOutlineSummaryText(data, stream);

      if (!chapters.length) {
        elements.outlineStreamNote.textContent = "总纲生成后，会在这里实时显示概览；细纲生成后，可点击章节查看对应细纲。";
        elements.outlineChapterList.innerHTML = '<div class="story-inline-note">章节生成后会在这里出现可点击的章节列表。</div>';
        elements.outlineDetailPanel.textContent = "点击左侧章节后，这里会显示对应的细分大纲。";
        state.selectedOutlineChapter = null;
        return;
      }

      elements.outlineStreamNote.textContent = availableDetails.length
        ? `总纲已就绪，当前已生成 ${availableDetails.length}/${chapters.length} 个章节细纲。点击左侧章节可查看细分大纲。`
        : "总纲已就绪，章节细纲会随着生成过程逐步出现。";

      const chapterNumbers = chapters.map((chapter) => String(chapter.chapter_number));
      if (!state.selectedOutlineChapter || !chapterNumbers.includes(state.selectedOutlineChapter)) {
        state.selectedOutlineChapter = String((availableDetails[0] || chapters[0]).chapter_number);
      }

      elements.outlineChapterList.innerHTML = chapters.map((chapter) => {
        const chapterKey = String(chapter.chapter_number);
        const isActive = state.selectedOutlineChapter === chapterKey;
        const detailReady = Boolean(detailMap[chapterKey]);
        return `
          <button
            class="outline-chapter-button ${isActive ? "active" : ""}"
            data-outline-chapter="${chapterKey}"
            type="button"
          >
            <div class="outline-chapter-title">第 ${chapter.chapter_number} 章 · ${escapeHtml(chapter.title || "未命名章节")}</div>
            <div class="outline-chapter-meta">${detailReady ? "细纲已生成，可点击查看" : "细纲待生成，生成中会自动刷新"}</div>
          </button>
        `;
      }).join("");

      document.querySelectorAll("[data-outline-chapter]").forEach((button) => {
        button.addEventListener("click", () => {
          state.selectedOutlineChapter = button.dataset.outlineChapter;
          renderOutlineExplorer(data, detailMap, stream);
        });
      });

      const selectedChapter = chapters.find((chapter) => String(chapter.chapter_number) === state.selectedOutlineChapter) || chapters[0];
      const selectedKey = String(selectedChapter.chapter_number);
      elements.outlineDetailPanel.textContent = detailMap[selectedKey] || [
        `# 第 ${selectedChapter.chapter_number} 章 · ${selectedChapter.title || "未命名章节"}`,
        "",
        "该章节的细分大纲还在生成中。",
        "",
        `当前目标：${selectedChapter.goal || "未记录"}`,
        `核心冲突：${selectedChapter.conflict || "未记录"}`,
        `关键转折：${selectedChapter.turning_point || "未记录"}`,
        `章节钩子：${selectedChapter.cliffhanger || "未记录"}`,
      ].join("\n");
    }

    function renderJob(job) {
      state.currentRunDir = job.run_dir || null;
      const logText = (job.logs || []).join("\\n");
      if (logText !== state.lastLogSignature) {
        state.lastLogSignature = logText;
        elements.logsPanel.textContent = logText || "任务已创建，等待日志...";
      }
      elements.outputPath.textContent = job.run_dir || "任务尚未产出目录";
      elements.openOutputButton.disabled = !job.run_dir;
      renderStreamMetrics(job.stream || {});
      renderOutlineExplorer(job.outline_data || {}, job.chapter_details || {}, job.stream || {});
      if (job.novel) {
        elements.novelPanel.textContent = job.novel;
      }
      if (job.story_state && Object.keys(job.story_state).length) {
        renderStoryState(job.story_state || {});
      }
      if (job.manifest && Object.keys(job.manifest).length) {
        elements.manifestPanel.textContent = JSON.stringify(job.manifest || {}, null, 2);
      }

      if (job.status === "done") {
        setStatus("done", "生成完成");
        if (!job.novel) {
          elements.novelPanel.textContent = "未生成 novel.md";
        }
        if (!job.story_state || !Object.keys(job.story_state).length) {
          renderStoryState({});
        }
        if (!job.manifest || !Object.keys(job.manifest).length) {
          elements.manifestPanel.textContent = JSON.stringify({}, null, 2);
        }
      } else if (job.status === "error") {
        setStatus("error", job.error || "生成失败");
        elements.manifestPanel.textContent = JSON.stringify({ error: job.error }, null, 2);
      } else if (job.status === "running" || job.status === "queued") {
        setStatus("running", job.logs?.[job.logs.length - 1] || "正在生成...");
      } else {
        setStatus("idle", "待机");
      }
    }

    async function openOutput() {
      if (!state.currentJobId) {
        return;
      }
      try {
        await fetchJson(`/api/jobs/${state.currentJobId}/open`, { method: "POST", body: "{}" });
      } catch (error) {
        alert(error.message);
      }
    }

    function importJsonFile(file) {
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const data = JSON.parse(String(reader.result));
          setFormValues(data);
          resetImportedProjectState();
          elements.resumeHint.textContent = "已导入 JSON；当前将按新项目生成。";
          setStatus("idle", "已导入需求 JSON");
          elements.logsPanel.textContent += "\\n已导入本地 JSON。";
        } catch (error) {
          alert(`JSON 解析失败：${error.message}`);
        }
      };
      reader.readAsText(file, "utf-8");
    }

    document.querySelectorAll(".tab").forEach((tab) => {
      tab.addEventListener("click", () => activateTab(tab.dataset.tab));
    });

    document.querySelectorAll("textarea.auto-resize").forEach((textarea) => {
      autoResizeTextarea(textarea);
      textarea.addEventListener("input", () => autoResizeTextarea(textarea));
    });

    elements.modelPreset.addEventListener("change", syncModelInputVisibility);
    elements.loadExampleButton.addEventListener("click", () => loadBootstrap().catch((error) => {
      alert(error.message);
    }));
    elements.importJsonButton.addEventListener("click", () => elements.jsonFileInput.click());
    elements.jsonFileInput.addEventListener("change", (event) => {
      const [file] = event.target.files;
      if (file) {
        importJsonFile(file);
      }
      event.target.value = "";
    });
    elements.pickProjectButton.addEventListener("click", pickProjectDirectory);
    elements.clearProjectButton.addEventListener("click", clearImportedProject);
    elements.randomIdeaButton.addEventListener("click", randomizeIdeaPack);
    elements.generateButton.addEventListener("click", startGeneration);
    elements.openOutputButton.addEventListener("click", openOutput);
    elements.projectMode.addEventListener("change", () => {
      if (!elements.projectModeField.classList.contains("hidden")) {
        elements.resumeHint.textContent = `已导入项目目录。当前模式：${elements.projectMode.value === "rewrite" ? "重写" : "续写"}。`;
      }
    });

    syncControlState();
    loadBootstrap().catch((error) => {
      setStatus("error", error.message);
      elements.logsPanel.textContent += `\\n示例加载失败：${error.message}`;
    });
  </script>
</body>
</html>
"""


@dataclass
class JobRecord:
    id: str
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    request_data: Dict[str, Any] = field(default_factory=dict)
    options_data: Dict[str, Any] = field(default_factory=dict)
    api_key: Optional[str] = None
    logs: List[str] = field(default_factory=list)
    run_dir: Optional[str] = None
    outline: str = ""
    novel: str = ""
    outline_data: Dict[str, Any] = field(default_factory=dict)
    chapter_details: Dict[str, str] = field(default_factory=dict)
    chapter_drafts: List[Dict[str, Any]] = field(default_factory=list)
    stream: Dict[str, Any] = field(default_factory=dict)
    manifest: Dict[str, Any] = field(default_factory=dict)
    story_state: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    def snapshot(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "created_at": self.created_at,
            "request_data": copy.deepcopy(self.request_data),
            "options_data": copy.deepcopy(self.options_data),
            "logs": list(self.logs),
            "run_dir": self.run_dir,
            "outline": self.outline,
            "novel": self.novel,
            "outline_data": copy.deepcopy(self.outline_data),
            "chapter_details": copy.deepcopy(self.chapter_details),
            "chapter_drafts": copy.deepcopy(self.chapter_drafts),
            "stream": copy.deepcopy(self.stream),
            "manifest": copy.deepcopy(self.manifest),
            "story_state": copy.deepcopy(self.story_state),
            "error": self.error,
        }


class JobManager:
    def __init__(self, base_dir: Path, example_spec_path: Path, dotenv_path: Path) -> None:
        self.base_dir = base_dir
        self.example_spec_path = example_spec_path
        self.dotenv_path = dotenv_path
        self._jobs: Dict[str, JobRecord] = {}
        self._lock = threading.Lock()

    def example_payload(self) -> Dict[str, Any]:
        return json.loads(self.example_spec_path.read_text(encoding="utf-8"))

    def bootstrap_payload(self) -> Dict[str, Any]:
        runtime_env = load_runtime_env(self.dotenv_path)
        default_model = runtime_env.get("AUTONOVEL_MODEL", "mimo-v2-flash")
        return {
            "example": self.example_payload(),
            "novel_types": list(NOVEL_TYPE_OPTIONS),
            "model_options": build_model_options(default_model),
            "defaults": {
                "output_dir": str(self.base_dir / "outputs"),
                "model": default_model,
                "has_api_key": bool(runtime_env.get("OPENAI_API_KEY", "").strip()),
                "default_novel_type": DEFAULT_NOVEL_TYPE,
            },
        }

    def generate_idea_pack(self, novel_type: str, options_data: Dict[str, Any]) -> Dict[str, Any]:
        runtime_env = load_runtime_env(self.dotenv_path)
        idea_pack, source = generate_idea_pack(
            IdeaPackOptions(
                novel_type=str(novel_type).strip() or DEFAULT_NOVEL_TYPE,
                model=(options_data.get("model") or None),
                api_key=(options_data.get("api_key") or None),
                dotenv_path=self.dotenv_path,
            )
        )
        output_root = Path(
            options_data.get("output_dir") or (self.base_dir / "outputs")
        ).expanduser()
        saved_paths = self._save_idea_pack(
            idea_pack=idea_pack,
            source=source,
            model=(options_data.get("model") or runtime_env.get("AUTONOVEL_MODEL") or "mimo-v2-flash"),
            output_root=output_root,
        )
        return {
            "idea_pack": idea_pack,
            "source": source,
            "saved_json_path": str(saved_paths["json"]),
            "saved_markdown_path": str(saved_paths["markdown"]),
        }

    @staticmethod
    def _render_idea_pack_markdown(
        idea_pack: Dict[str, Any],
        source: str,
        model: str,
        saved_at: str,
    ) -> str:
        must_include = idea_pack.get("must_include", [])
        avoid = idea_pack.get("avoid", [])
        lines = [
            f"# 随机灵感包：{idea_pack.get('novel_type', DEFAULT_NOVEL_TYPE)}",
            "",
            f"- 保存时间：{saved_at}",
            f"- 生成来源：{source}",
            f"- 模型：{model}",
            "",
            "## Premise",
            str(idea_pack.get("premise", "")).strip(),
            "",
            "## 背景设定",
            str(idea_pack.get("setting", "")).strip(),
            "",
            "## 核心爆点",
            str(idea_pack.get("core_hook", "")).strip(),
            "",
            "## 题材标签",
            str(idea_pack.get("genre", "")).strip(),
            "",
            "## 目标读者",
            str(idea_pack.get("target_reader", "")).strip(),
            "",
            "## 整体氛围",
            str(idea_pack.get("tone", "")).strip(),
            "",
            "## 写作风格",
            str(idea_pack.get("writing_style", "")).strip(),
            "",
            "## 必须包含",
        ]
        lines.extend(f"- {item}" for item in must_include)
        lines.extend(["", "## 明确避免"])
        lines.extend(f"- {item}" for item in avoid)
        return "\n".join(lines).strip()

    def _save_idea_pack(
        self,
        *,
        idea_pack: Dict[str, Any],
        source: str,
        model: str,
        output_root: Path,
    ) -> Dict[str, Path]:
        idea_pack_dir = ensure_dir(output_root / "idea-packs")
        stem = f"{timestamp_slug()}-idea-pack-{uuid.uuid4().hex[:6]}"
        json_path = idea_pack_dir / f"{stem}.json"
        markdown_path = idea_pack_dir / f"{stem}.md"
        saved_at = time.strftime("%Y-%m-%d %H:%M:%S")
        snapshot = {
            **idea_pack,
            "_meta": {
                "saved_at": saved_at,
                "source": source,
                "model": model,
                "saved_from": "random_idea_pack",
            },
        }
        write_json(json_path, snapshot)
        write_text(
            markdown_path,
            self._render_idea_pack_markdown(
                idea_pack=idea_pack,
                source=source,
                model=model,
                saved_at=saved_at,
            ),
        )
        return {
            "json": json_path,
            "markdown": markdown_path,
        }

    def import_project(self, project_dir: str) -> Dict[str, Any]:
        project = inspect_project(Path(project_dir).expanduser())
        project["output_dir"] = str(Path(project["run_dir"]).parent)
        return project

    def pick_directory(self) -> str:
        return pick_directory_dialog("请选择要导入的项目目录")

    def start_job(self, request_data: Dict[str, Any], options_data: Dict[str, Any]) -> Dict[str, Any]:
        sanitized_options = dict(options_data)
        sanitized_options.pop("api_key", None)
        job = JobRecord(
            id=uuid.uuid4().hex[:12],
            request_data=dict(request_data),
            options_data=sanitized_options,
            api_key=options_data.get("api_key") or None,
        )
        with self._lock:
            self._jobs[job.id] = job

        thread = threading.Thread(
            target=self._run_job,
            args=(job.id,),
            daemon=True,
        )
        thread.start()
        return job.snapshot()

    def get_job(self, job_id: str) -> Dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            self._refresh_job_artifacts(job)
            return job.snapshot()

    def _refresh_job_artifacts(self, job: JobRecord) -> None:
        if not job.run_dir:
            return
        run_dir = Path(job.run_dir)
        if not run_dir.exists():
            return

        outline_path = run_dir / "outline.md"
        novel_path = run_dir / "novel.md"
        manifest_path = run_dir / "manifest.json"
        story_state_path = run_dir / "story_state.json"

        try:
            if outline_path.exists():
                job.outline = outline_path.read_text(encoding="utf-8")
            if manifest_path.exists():
                job.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if story_state_path.exists():
                job.story_state = json.loads(story_state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return

        try:
            snapshot = load_project_snapshot(run_dir)
        except Exception:
            snapshot = None

        chapter_details = self._load_chapter_detail_markdowns(run_dir)
        if snapshot is None:
            job.chapter_details = chapter_details
            job.stream = self._build_fallback_stream(run_dir, chapter_details)
            if novel_path.exists():
                try:
                    job.novel = novel_path.read_text(encoding="utf-8")
                except OSError:
                    pass
            return

        job.outline_data = snapshot.outline.to_dict()
        job.chapter_details = chapter_details
        job.chapter_drafts = [chapter.to_dict() for chapter in snapshot.chapters]
        job.stream = self._build_stream_payload(snapshot, chapter_details)

        if novel_path.exists():
            try:
                job.novel = novel_path.read_text(encoding="utf-8")
            except OSError:
                job.novel = self._render_live_novel_preview(snapshot)
        else:
            job.novel = self._render_live_novel_preview(snapshot)

    @staticmethod
    def _load_chapter_detail_markdowns(run_dir: Path) -> Dict[str, str]:
        details: Dict[str, str] = {}
        for path in sorted(run_dir.glob("chapter-*-outline.md")):
            stem = path.stem
            parts = stem.split("-")
            if len(parts) < 3:
                continue
            chapter_number = parts[1]
            try:
                details[str(int(chapter_number))] = path.read_text(encoding="utf-8")
            except OSError:
                continue
        return details

    @staticmethod
    def _build_stream_payload(snapshot: Any, chapter_details: Dict[str, str]) -> Dict[str, Any]:
        completed = len(snapshot.chapters)
        target = snapshot.request.chapter_count
        latest_completed = snapshot.chapters[-1].chapter_number if snapshot.chapters else 0
        latest_title = snapshot.chapters[-1].title if snapshot.chapters else ""
        return {
            "target_chapters": target,
            "completed_chapters": completed,
            "detail_ready_chapters": len(chapter_details),
            "outline_ready": bool(snapshot.outline.chapter_outline),
            "latest_completed_chapter": latest_completed,
            "latest_completed_title": latest_title,
            "remaining_chapters": max(0, target - completed),
        }

    @staticmethod
    def _build_fallback_stream(run_dir: Path, chapter_details: Dict[str, str]) -> Dict[str, Any]:
        chapter_count = len(list(run_dir.glob("chapter-??.md")))
        return {
            "target_chapters": 0,
            "completed_chapters": chapter_count,
            "detail_ready_chapters": len(chapter_details),
            "outline_ready": (run_dir / "outline.md").exists(),
            "latest_completed_chapter": chapter_count,
            "latest_completed_title": "",
            "remaining_chapters": 0,
        }

    @staticmethod
    def _render_live_novel_preview(snapshot: Any) -> str:
        if not snapshot.chapters:
            return "章节生成后会在这里实时刷新正文。"
        parts = [f"# {snapshot.outline.title}", "", snapshot.outline.one_liner, ""]
        for chapter in snapshot.chapters:
            parts.append(f"## {chapter_heading(chapter.chapter_number, chapter.title)}")
            parts.append("")
            parts.append(chapter.body_markdown)
            parts.append("")
            if chapter.recap:
                parts.append(f"本章总结：{chapter.recap}")
            if chapter.ending_hook:
                parts.append(f"章末钩子：{chapter.ending_hook}")
            parts.append("")
        return "\n".join(parts).strip()

    def open_job_output(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            if not job.run_dir:
                raise FileNotFoundError("当前任务还没有输出目录。")
            run_dir = Path(job.run_dir)

        if not run_dir.exists():
            raise FileNotFoundError(f"输出目录不存在：{run_dir}")

        if sys.platform == "darwin":
            subprocess.run(["open", str(run_dir)], check=False)
        elif os.name == "nt":
            os.startfile(run_dir)  # type: ignore[attr-defined]
        else:
            subprocess.run(["xdg-open", str(run_dir)], check=False)

    def _run_job(self, job_id: str) -> None:
        def emit(message: str) -> None:
            with self._lock:
                job = self._jobs[job_id]
                job.status = "running"
                job.logs.append(message)
                for prefix in ("已创建输出目录：", "已加载续写项目：", "已加载重写项目："):
                    if message.startswith(prefix):
                        job.run_dir = message[len(prefix) :].strip()
                        break
                self._refresh_job_artifacts(job)

        with self._lock:
            job = self._jobs[job_id]
            job.status = "running"
            request_data = dict(job.request_data)
            options_data = dict(job.options_data)
            api_key = job.api_key

        options = GenerationOptions(
            output_dir=Path(options_data.get("output_dir") or (self.base_dir / "outputs")).expanduser(),
            model=options_data.get("model") or None,
            dry_run=bool(options_data.get("dry_run")),
            api_key=api_key,
            dotenv_path=self.dotenv_path,
            resume_from=(
                Path(options_data.get("resume_from")).expanduser()
                if options_data.get("resume_from")
                else None
            ),
            project_mode=str(options_data.get("project_mode") or "resume"),
        )

        try:
            emit("任务已创建，准备开始生成。")
            run_dir = generate_novel(request_data, options, progress_callback=emit)
            outline = (run_dir / "outline.md").read_text(encoding="utf-8")
            novel = (run_dir / "novel.md").read_text(encoding="utf-8")
            manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
            story_state_path = run_dir / "story_state.json"
            story_state = (
                json.loads(story_state_path.read_text(encoding="utf-8"))
                if story_state_path.exists()
                else {}
            )

            with self._lock:
                job = self._jobs[job_id]
                job.status = "done"
                job.run_dir = str(run_dir)
                job.outline = outline
                job.novel = novel
                job.manifest = manifest
                job.story_state = story_state
                job.logs.append("任务完成。")
        except Exception as exc:
            with self._lock:
                job = self._jobs[job_id]
                job.status = "error"
                self._refresh_job_artifacts(job)
                job.error = str(exc)
                job.logs.append(f"任务失败：{exc}")


class AutonovelHTTPServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], manager: JobManager) -> None:
        super().__init__(server_address, AutonovelRequestHandler)
        self.manager = manager


class AutonovelRequestHandler(BaseHTTPRequestHandler):
    server: AutonovelHTTPServer

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_html(INDEX_HTML)
            return
        if parsed.path == "/api/bootstrap":
            self._send_json(self.server.manager.bootstrap_payload())
            return
        if parsed.path == "/api/example":
            self._send_json({"example": self.server.manager.example_payload()})
            return

        job_id = self._extract_job_id(parsed.path)
        if job_id is not None and parsed.path == f"/api/jobs/{job_id}":
            try:
                job = self.server.manager.get_job(job_id)
            except KeyError:
                self._send_json({"error": "任务不存在。"}, status=404)
                return
            self._send_json({"job": job})
            return

        self._send_json({"error": "未找到请求路径。"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/idea-pack":
            try:
                payload = self._read_json()
            except json.JSONDecodeError:
                self._send_json({"error": "请求体不是合法 JSON。"}, status=400)
                return
            try:
                response = self.server.manager.generate_idea_pack(
                    payload.get("novel_type", DEFAULT_NOVEL_TYPE),
                    payload.get("options", {}),
                )
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self._send_json(response)
            return

        if parsed.path == "/api/project-import":
            try:
                payload = self._read_json()
            except json.JSONDecodeError:
                self._send_json({"error": "请求体不是合法 JSON。"}, status=400)
                return
            try:
                project = self.server.manager.import_project(payload.get("project_dir", ""))
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self._send_json({"project": project})
            return

        if parsed.path == "/api/pick-directory":
            try:
                self._read_json()
            except json.JSONDecodeError:
                self._send_json({"error": "请求体不是合法 JSON。"}, status=400)
                return
            try:
                directory = self.server.manager.pick_directory()
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self._send_json({"directory": directory})
            return

        if parsed.path == "/api/jobs":
            try:
                payload = self._read_json()
            except json.JSONDecodeError:
                self._send_json({"error": "请求体不是合法 JSON。"}, status=400)
                return
            request_data = payload.get("request", {})
            options_data = payload.get("options", {})
            try:
                job = self.server.manager.start_job(request_data, options_data)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self._send_json({"job": job}, status=201)
            return

        job_id = self._extract_job_id(parsed.path)
        if job_id is not None and parsed.path == f"/api/jobs/{job_id}/open":
            try:
                self._read_json()
            except json.JSONDecodeError:
                self._send_json({"error": "请求体不是合法 JSON。"}, status=400)
                return
            try:
                self.server.manager.open_job_output(job_id)
            except KeyError:
                self._send_json({"error": "任务不存在。"}, status=404)
                return
            except FileNotFoundError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self._send_json({"ok": True})
            return

        self._send_json({"error": "未找到请求路径。"}, status=404)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _read_json(self) -> Dict[str, Any]:
        content_length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(content_length) if content_length else b"{}"
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def _send_html(self, body: str, status: int = 200) -> None:
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _send_json(self, payload: Dict[str, Any], status: int = 200) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    @staticmethod
    def _extract_job_id(path: str) -> Optional[str]:
        parts = path.strip("/").split("/")
        if len(parts) >= 3 and parts[0] == "api" and parts[1] == "jobs":
            return parts[2]
        return None


def pick_directory_dialog(prompt: str) -> str:
    pickers = []
    if sys.platform == "darwin":
        pickers.append(_pick_directory_macos)
    elif os.name == "nt":
        pickers.append(_pick_directory_windows)
    else:
        pickers.append(_pick_directory_linux)
    pickers.append(_pick_directory_tkinter)

    last_error: Exception | None = None
    for picker in pickers:
        try:
            selected = picker(prompt)
        except FileNotFoundError as exc:
            last_error = exc
            continue
        except Exception as exc:
            last_error = exc
            continue
        if not selected:
            return ""
        return str(Path(selected).expanduser())

    if last_error is not None:
        raise RuntimeError("当前环境无法打开文件夹选择器，请确认你是在本机桌面环境中启动 GUI 后再试。")
    return ""


def _pick_directory_macos(prompt: str) -> str:
    script = f'set chosenFolder to POSIX path of (choose folder with prompt "{prompt}")'
    completed = subprocess.run(
        ["osascript", "-e", script],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        error_text = (completed.stderr or completed.stdout or "").strip()
        if "User canceled" in error_text:
            return ""
        raise RuntimeError(error_text or "无法打开 macOS 文件夹选择器。")
    return (completed.stdout or "").strip()


def _pick_directory_windows(prompt: str) -> str:
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        f'$dialog = New-Object System.Windows.Forms.FolderBrowserDialog; $dialog.Description = "{prompt}"; '
        "$dialog.ShowNewFolderButton = $false; "
        "if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { "
        "Write-Output $dialog.SelectedPath }"
    )
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError((completed.stderr or completed.stdout or "").strip() or "无法打开 Windows 文件夹选择器。")
    return (completed.stdout or "").strip()


def _pick_directory_linux(prompt: str) -> str:
    completed = subprocess.run(
        ["zenity", "--file-selection", "--directory", "--title", prompt],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode == 1:
        return ""
    if completed.returncode != 0:
        raise RuntimeError((completed.stderr or completed.stdout or "").strip() or "无法打开 Linux 文件夹选择器。")
    return (completed.stdout or "").strip()


def _pick_directory_tkinter(prompt: str) -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:  # pragma: no cover - depends on local Tk support
        raise FileNotFoundError("tkinter 不可用。") from exc

    root = tk.Tk()
    root.withdraw()
    root.update()
    try:
        selected = filedialog.askdirectory(title=prompt, mustexist=True)
    finally:
        root.destroy()
    return str(selected or "").strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Autonovel 本地 Web GUI")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=8765, help="监听端口，默认 8765")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    return parser


def create_server(host: str, port: int) -> AutonovelHTTPServer:
    manager = JobManager(
        base_dir=BASE_DIR,
        example_spec_path=EXAMPLE_SPEC_PATH,
        dotenv_path=DEFAULT_DOTENV_PATH,
    )
    return AutonovelHTTPServer((host, port), manager)


def _is_address_in_use_error(exc: OSError) -> bool:
    return exc.errno in {
        errno.EADDRINUSE,
        48,  # macOS
        98,  # Linux
        10048,  # Windows
    }


def _port_is_available(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def create_server_with_fallback(
    host: str,
    requested_port: int,
    max_fallbacks: int = 20,
) -> tuple[AutonovelHTTPServer, int]:
    candidate_ports = [requested_port]
    candidate_ports.extend(requested_port + offset for offset in range(1, max_fallbacks + 1))

    last_error: OSError | None = None
    for port in candidate_ports:
        if port != requested_port and not _port_is_available(host, port):
            continue
        try:
            return create_server(host, port), port
        except OSError as exc:
            if _is_address_in_use_error(exc):
                last_error = exc
                continue
            raise

    if last_error is not None:
        raise last_error
    raise OSError("未找到可用端口。")


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    server, actual_port = create_server_with_fallback(args.host, args.port)
    url = f"http://{args.host}:{actual_port}"
    if actual_port != args.port:
        print(f"端口 {args.port} 已被占用，已自动切换到 {actual_port}。")
    print(f"Autonovel Web GUI 已启动：{url}")
    print("按 Ctrl+C 退出。")

    if not args.no_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务器...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
