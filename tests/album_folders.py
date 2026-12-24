#!/usr/bin/env python3
"""propose() of contrib/cmus-b2-add keeps only album folders inside the music library."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
from types import SimpleNamespace
from unittest import mock

contrib = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "contrib")
targets = {"good": "rock/AC⁄DC/1980 - Back in Black...", "parent": "../music2/album", "inner": "rock/../../album",
           "dot": "rock/./album", "empty": "rock//album"}

with tempfile.TemporaryDirectory() as home:
    os.environ["HOME"] = home
    sys.dont_write_bytecode = True
    sys.path.insert(0, contrib)
    sys.modules.update(anthropic=mock.MagicMock(), libtorrent=mock.MagicMock())
    sys.argv = ["cmus-b2-add"]
    loader = importlib.machinery.SourceFileLoader("cmus_b2_add", os.path.join(contrib, "cmus-b2-add"))
    add = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(add)

    text = json.dumps({"albums": [{"source": s, "target": t, "exists": "", "why": ""} for s, t in targets.items()]})
    add.anthropic.Anthropic().beta.messages.create.return_value = SimpleNamespace(
        stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)], usage=mock.MagicMock())
    plan, rows = add.propose([])
    assert plan == {"good": targets["good"]}, plan
    assert {s for s, target, _ in rows if target is None} == set(targets) - {"good"}, rows
