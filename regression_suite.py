import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ["IGUANA_SKIP_MODEL_LOAD"] = "1"
os.environ["IGUANA_API_KEY"] = "regression-suite-api-key"

from fastapi.testclient import TestClient

import api
from iguana_core import ascii_art as ascii_art_core
from iguana_core import request_routing as request_routing_core
from iguana_core.assistant_turn import run_assistant_turn_detailed as core_run_assistant_turn_detailed
import main
import start


class IguanaRegressionSuite(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.temp_dir.cleanup)
        self.temp_root = Path(self.temp_dir.name)
        self.workspace_root = self.temp_root / "workspace"
        self.state_root = self.temp_root / "state"
        self.runtime_root = self.temp_root / "runtime"
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.state_root.mkdir(parents=True, exist_ok=True)
        self.runtime_root.mkdir(parents=True, exist_ok=True)

        self.original_globals = {
            "WORKSPACE_ROOT": main.WORKSPACE_ROOT,
            "STATE_ROOT": main.STATE_ROOT,
            "RUNTIME_ROOT": main.RUNTIME_ROOT,
            "SESSION_ARCHIVE_DIR": main.SESSION_ARCHIVE_DIR,
            "WORKSPACE_SEMANTIC_INDEX_FILE": main.WORKSPACE_SEMANTIC_INDEX_FILE,
            "TOPIC_DOSSIER_CACHE_FILE": main.TOPIC_DOSSIER_CACHE_FILE,
            "BACKGROUND_TASK_STORE": main.BACKGROUND_TASK_STORE,
            "BACKGROUND_TASK_LOG_DIR": main.BACKGROUND_TASK_LOG_DIR,
            "PENDING_FILE_EDIT_STORE": main.PENDING_FILE_EDIT_STORE,
            "PROFILE_NOTES_FILE": main.PROFILE_NOTES_FILE,
            "PROJECT_MEMORY_FILE": main.PROJECT_MEMORY_FILE,
            "SESSION_MEMORY_INDEX_FILE": main.SESSION_MEMORY_INDEX_FILE,
        }
        self.original_api_globals = {
            "STATE_ROOT": api.STATE_ROOT,
            "SESSIONS_DIR": api.SESSIONS_DIR,
            "PROFILE_FILE": api.PROFILE_FILE,
            "RATE_LIMIT_DB_FILE": api.RATE_LIMIT_DB_FILE,
            "SECURITY_FILE": api.SECURITY_FILE,
            "CONFIGURED_API_KEYS": list(api.CONFIGURED_API_KEYS),
        }

        main.WORKSPACE_ROOT = self.workspace_root
        main.STATE_ROOT = self.state_root
        main.RUNTIME_ROOT = self.runtime_root
        main.SESSION_ARCHIVE_DIR = self.state_root / "sessions"
        main.WORKSPACE_SEMANTIC_INDEX_FILE = self.runtime_root / "workspace_semantic_index.json"
        main.TOPIC_DOSSIER_CACHE_FILE = self.runtime_root / "topic_dossiers.json"
        main.BACKGROUND_TASK_STORE = self.runtime_root / "background_tasks.json"
        main.BACKGROUND_TASK_LOG_DIR = self.runtime_root / "background_tasks"
        main.PENDING_FILE_EDIT_STORE = self.runtime_root / "pending_file_edits.json"
        main.PROFILE_NOTES_FILE = self.state_root / "profile.json"
        main.PROJECT_MEMORY_FILE = self.state_root / "project_memory.json"
        main.SESSION_MEMORY_INDEX_FILE = self.state_root / "session_memory.json"
        main.ensure_state_root()
        main.ensure_runtime_root()

        api.STATE_ROOT = self.state_root
        api.SESSIONS_DIR = self.state_root / "sessions"
        api.PROFILE_FILE = self.state_root / "profile.json"
        api.RATE_LIMIT_DB_FILE = self.state_root / "rate_limits.db"
        api.SECURITY_FILE = self.state_root / "security.json"
        api.CONFIGURED_API_KEYS = ["regression-suite-api-key"]
        api.ensure_state_dirs()
        api.load_rate_limit_state()

        self.addCleanup(self.restore_main_globals)

    def restore_main_globals(self):
        for name, value in self.original_globals.items():
            setattr(main, name, value)
        for name, value in self.original_api_globals.items():
            setattr(api, name, value)

    def test_factual_router_prefers_mid_search(self):
        tool_call = main.plan_tool_call(
            "What caused World War 2 besides Hitler and the Treaty of Versailles?",
            execution_context={"session_id": "router"},
        )
        self.assertIsNotNone(tool_call)
        self.assertEqual(tool_call["tool_name"], "mid_search")

    def test_price_query_router_prefers_web_search_for_commodity(self):
        tool_call = main.plan_tool_call(
            "What is the price of silver?",
            execution_context={"session_id": "router-price-commodity"},
        )
        self.assertIsNotNone(tool_call)
        self.assertEqual(tool_call["tool_name"], "web_search")
        self.assertEqual(tool_call["arguments"].get("query"), "What is the price of silver")

    def test_price_query_router_prefers_web_search_for_vehicle(self):
        tool_call = main.plan_tool_call(
            "What is the price of a new Mercedes A Class all blacked out?",
            execution_context={"session_id": "router-price-vehicle"},
        )
        self.assertIsNotNone(tool_call)
        self.assertEqual(tool_call["tool_name"], "web_search")
        self.assertEqual(
            tool_call["arguments"].get("query"),
            "What is the price of a new Mercedes A Class all blacked out",
        )

    def test_browser_console_request_profile_prefers_javascript(self):
        profile = main.infer_coding_request_profile(
            "Can you code in an advanced ad blocker so that I can input it into the web console."
        )
        self.assertEqual(profile["requested_language"], "javascript")
        self.assertEqual(profile["runtime_target"], "browser_console")

    def test_infer_coding_request_profile_extracts_constraints(self):
        profile = main.infer_coding_request_profile(
            "Write a Python script in one file with no external dependencies, no classes, and no comments."
        )
        self.assertEqual(profile["requested_language"], "python")
        self.assertTrue(profile["single_file"])
        self.assertTrue(profile["no_external_dependencies"])
        self.assertTrue(profile["no_classes"])
        self.assertTrue(profile["no_comments"])
        self.assertTrue(profile["constraint_instructions"])

    def test_infer_coding_request_profile_recognizes_additional_languages(self):
        cases = [
            ("Write this in C.", "c"),
            ("Write this in C++.", "cpp"),
            ("Write this in C#.", "csharp"),
            ("Write this in Ruby.", "ruby"),
            ("Write this in Kotlin.", "kotlin"),
            ("Write this in Swift.", "swift"),
            ("Write this in ASM.", "assembly"),
        ]
        for message, expected_language in cases:
            with self.subTest(message=message):
                profile = main.infer_coding_request_profile(message)
                self.assertEqual(profile["requested_language"], expected_language)

    def test_normalize_code_block_language_recognizes_additional_aliases(self):
        cases = [
            ("c++", "int main() { return 0; }", "cpp"),
            ("cs", "class Program {}", "csharp"),
            ("rb", "puts 'hi'", "ruby"),
            ("kt", "fun main() = println(\"hi\")", "kotlin"),
            ("swift", "print(\"hi\")", "swift"),
            ("asm", "mov eax, 1", "assembly"),
        ]
        for language, code, expected_language in cases:
            with self.subTest(language=language):
                self.assertEqual(main.normalize_code_block_language(language, code), expected_language)

    def test_additional_language_validations_report_expected_stages(self):
        cases = [
            ("c", "int main(void) { return 0; }", {"compile", "lint"}),
            ("cpp", "int main() { return 0; }", {"compile", "lint"}),
            ("csharp", "public class Program { public static void Main() {} }", {"compile", "lint"}),
            ("ruby", "puts 'hi'", {"compile"}),
            ("kotlin", "fun main() { println(\"hi\") }", {"compile"}),
            ("swift", "print(\"hi\")", {"compile"}),
        ]
        for language, code, expected_stages in cases:
            with self.subTest(language=language):
                results = main.run_standalone_code_validations(language, code)
                stage_names = {stage_name for stage_name, _stage_ok, _stage_output in results}
                self.assertTrue(expected_stages.issubset(stage_names))

    def test_assembly_profile_enables_low_level_guidance(self):
        profile = main.infer_coding_request_profile("Write this in assembly.")
        self.assertEqual(profile["requested_language"], "assembly")
        self.assertTrue(profile["low_level_target"])
        joined_instructions = "\n".join(profile["constraint_instructions"]).lower()
        self.assertIn("architecture", joined_instructions)
        self.assertIn("calling convention", joined_instructions)

    def test_generate_coding_response_includes_low_level_prompt_rules_for_assembly(self):
        captured_messages = []
        responses = iter([
            "- Pick one architecture\n- Keep syntax consistent\n- State assumptions in notes",
            "Plan\n- Use one target.\n\nCode\n```asm\nmov eax, 1\n```\n\nNotes\n- Target: x86 Windows NASM syntax.",
        ])

        def fake_generate_response_text(messages, **_kwargs):
            captured_messages.append(messages)
            return next(responses)

        result = request_routing_core.generate_coding_response(
            [{"role": "user", "content": "Write this in assembly."}],
            "Write this in assembly.",
            generate_response_text_fn=fake_generate_response_text,
            validate_generated_code_response_fn=lambda _response_text, request_profile=None: [],
            max_coding_plan_tokens=64,
            max_coding_response_tokens=256,
            max_coding_rewrite_attempts=1,
            max_coding_validation_attempts=0,
            infer_coding_request_profile_fn=main.infer_coding_request_profile,
        )

        self.assertIn("```asm", result)
        serialized_messages = "\n".join(
            message.get("content", "")
            for message_batch in captured_messages
            for message in message_batch
            if message.get("role") == "system"
        ).lower()
        self.assertIn("architecture", serialized_messages)
        self.assertIn("assembler dialect", serialized_messages)
        self.assertIn("calling conventions", serialized_messages)

    def test_browser_console_validation_rejects_python_server_code(self):
        response_text = """Plan
- Remove ad-like elements.

Code
```python
from fastapi import FastAPI
app = FastAPI()
```
"""
        issues = main.validate_generated_code_response(
            response_text,
            request_profile=main.infer_coding_request_profile(
                "Can you code in an advanced ad blocker so that I can input it into the web console."
            ),
        )
        self.assertTrue(any("javascript" in issue.lower() or "browser console" in issue.lower() for issue in issues))

    def test_validate_generated_code_response_flags_constraint_violations(self):
        response_text = """Plan
- Build a solution.

Code
```python
import requests

class Client:
    # comment
    pass
```

```python
print('second file')
```
"""
        issues = main.validate_generated_code_response(
            response_text,
            request_profile={
                "requested_language": "python",
                "runtime_target": "",
                "forbidden_markers": [],
                "required_markers": [],
                "constraint_instructions": [],
                "no_external_dependencies": True,
                "no_classes": True,
                "single_file": True,
                "no_comments": True,
                "keep_api_stable": False,
            },
        )
        joined_issues = "\n".join(issues)
        self.assertIn("single-file solution", joined_issues)
        self.assertIn("no classes", joined_issues)
        self.assertIn("no comments", joined_issues)
        self.assertIn("non-standard Python imports", joined_issues)

    def test_ascii_art_router_prefers_ascii_artwork_tool(self):
        tool_call = main.plan_tool_call(
            "Make some ASCII art of a cat for the terminal.",
            execution_context={"session_id": "ascii-router"},
        )
        self.assertIsNotNone(tool_call)
        self.assertEqual(tool_call["tool_name"], "ascii_artwork")
        self.assertEqual(tool_call["arguments"].get("style"), "auto")

    def test_ascii_art_router_accepts_image_prompt_for_dragon(self):
        tool_call = main.plan_tool_call(
            "Generate an image of a dragon",
            execution_context={"session_id": "ascii-image-router"},
        )
        self.assertIsNotNone(tool_call)
        self.assertEqual(tool_call["tool_name"], "ascii_artwork")
        self.assertEqual(tool_call["arguments"].get("prompt"), "dragon")

    def test_ascii_art_router_strips_polite_words_from_image_prompt(self):
        tool_call = main.plan_tool_call(
            "Generate an image of a pizza please.",
            execution_context={"session_id": "ascii-pizza-router"},
        )
        self.assertIsNotNone(tool_call)
        self.assertEqual(tool_call["tool_name"], "ascii_artwork")
        self.assertEqual(tool_call["arguments"].get("prompt"), "pizza")

    def test_ascii_artwork_tool_returns_terminal_art(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "cat", "style": "auto", "width": 48},
            execution_context={"session_id": "ascii-tool"},
        )
        self.assertIn("ASCII artwork for: cat", result)
        self.assertIn("/\\_/\\", result)

    def test_ascii_artwork_banner_fallback_includes_prompt(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "hello terminal", "style": "banner", "width": 40},
            execution_context={"session_id": "ascii-banner"},
        )
        self.assertIn("ASCII artwork for: hello terminal", result)
        self.assertIn("ASCII ARTWORK", result)
        self.assertIn("HELLO TERMINAL", result)

    def test_ascii_artwork_supports_more_builtin_templates(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "rocket", "style": "auto", "width": 48},
            execution_context={"session_id": "ascii-rocket"},
        )
        self.assertIn("ASCII artwork for: rocket", result)
        self.assertIn("/==\\", result)

    def test_ascii_artwork_catalog_is_broad(self):
        self.assertGreaterEqual(len(ascii_art_core.ASCII_ART_TEMPLATES), 45)
        for subject_name in ["mansion", "house", "car", "train", "terminal", "rabbit", "penguin", "pizza", "burger", "ramen"]:
            with self.subTest(subject=subject_name):
                self.assertIn(subject_name, ascii_art_core.ASCII_ART_TEMPLATES)
                self.assertIn(subject_name, ascii_art_core.ASCII_SUBJECT_KEYWORDS)

    def test_ascii_artwork_new_subjects_render_meaningful_shapes(self):
        cases = [
            ("car", "______"),
            ("terminal", "> iguana_"),
            ("rabbit", "(\\_/)"),
            ("pizza", ".-''''-."),
        ]
        for prompt, expected_fragment in cases:
            with self.subTest(prompt=prompt):
                result = main.execute_tool(
                    "ascii_artwork",
                    {"prompt": prompt, "style": "auto", "width": 48},
                    execution_context={"session_id": f"ascii-{prompt}"},
                )
                self.assertIn(expected_fragment, result)

    def test_ascii_artwork_renders_pizza_for_polite_image_prompt(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "pizza please", "style": "auto", "width": 48},
            execution_context={"session_id": "ascii-pizza"},
        )
        self.assertIn("ASCII artwork for: pizza", result)
        self.assertIn(".-''''-.", result)
        self.assertNotIn("ASCII ARTWORK", result)

    def test_ascii_artwork_generates_cityscape_for_unknown_image_prompt(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "cyberpunk city skyline", "style": "auto", "width": 56},
            execution_context={"session_id": "ascii-cityscape"},
        )
        self.assertIn("ASCII artwork for: cyberpunk city skyline", result)
        self.assertIn("=", result)
        self.assertIn("|", result)
        self.assertNotIn("ASCII ARTWORK", result)

    def test_ascii_artwork_generates_ocean_scene_for_unknown_prompt(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "stormy ocean waves", "style": "auto", "width": 56},
            execution_context={"session_id": "ascii-ocean"},
        )
        self.assertIn("ASCII artwork for: stormy ocean waves", result)
        self.assertIn("~", result)
        self.assertIn("/___\\", result)
        self.assertNotIn("ASCII ARTWORK", result)

    def test_ascii_artwork_generates_abstract_scene_for_generic_prompt(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "abstract spiral pattern", "style": "auto", "width": 52},
            execution_context={"session_id": "ascii-abstract"},
        )
        self.assertIn("ASCII artwork for: abstract spiral pattern", result)
        self.assertRegex(result, r"[*/+o\\-]")
        self.assertNotIn("ASCII ARTWORK", result)

    def test_ascii_art_router_detects_new_style_variants(self):
        tool_call = main.plan_tool_call(
            "Create a boxed ASCII logo of Iguana terminal.",
            execution_context={"session_id": "ascii-logo-router"},
        )
        self.assertIsNotNone(tool_call)
        self.assertEqual(tool_call["tool_name"], "ascii_artwork")
        self.assertEqual(tool_call["arguments"].get("style"), "logo")

    def test_ascii_artwork_minimal_style_uses_compact_variant(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "cat", "style": "minimal", "width": 32},
            execution_context={"session_id": "ascii-minimal"},
        )
        self.assertIn("ASCII artwork for: cat", result)
        self.assertIn("(='.'=)", result)

    def test_ascii_artwork_cute_style_uses_cute_variant(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "fox", "style": "cute", "width": 40},
            execution_context={"session_id": "ascii-cute"},
        )
        self.assertIn("ASCII artwork for: fox", result)
        self.assertIn("> ^ <", result)

    def test_ascii_artwork_wide_style_uses_wide_variant(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "rocket", "style": "wide", "width": 40},
            execution_context={"session_id": "ascii-wide"},
        )
        self.assertIn("ASCII artwork for: rocket", result)
        self.assertIn("NASA", result)

    def test_ascii_artwork_boxed_style_wraps_output(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "owl", "style": "boxed", "width": 40},
            execution_context={"session_id": "ascii-boxed"},
        )
        self.assertIn("ASCII artwork for: owl", result)
        self.assertIn("ASCII ART", result)
        self.assertIn("+", result)

    def test_ascii_artwork_generates_ascii_diagrams(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "build -> test -> release", "style": "diagram", "width": 60},
            execution_context={"session_id": "ascii-diagram"},
        )
        self.assertIn("ASCII artwork for: build -> test -> release", result)
        self.assertIn("-->", result)
        self.assertIn("BUILD", result)
        self.assertIn("RELEASE", result)

    def test_ascii_artwork_generates_boxed_terminal_logos(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "Iguana terminal logo", "style": "logo", "width": 44},
            execution_context={"session_id": "ascii-logo"},
        )
        self.assertIn("ASCII artwork for: Iguana terminal logo", result)
        self.assertIn("TERMINAL LOGO", result)
        self.assertIn("IGUANA TERMINAL LOGO", result)

    def test_ascii_artwork_renders_mansion_for_image_style_prompt(self):
        result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "an image of a mansion", "style": "wide", "width": 72},
            execution_context={"session_id": "ascii-mansion"},
        )
        self.assertIn("ASCII artwork for: mansion", result)
        self.assertIn("[]", result)
        self.assertIn("____", result)
        self.assertNotIn("ASCII ARTWORK", result)

    def test_codex_prompt_adds_coding_bias(self):
        prompt = main.build_system_prompt(assistant_mode="codex")
        self.assertIn("Codex mode", prompt)
        self.assertIn("Bias toward coding help", prompt)
        self.assertIn("run_cmd_command", prompt)
        self.assertIn("must be explicitly approved before execution", prompt)

    def test_codex_terminal_ready_mentions_approval_gated_cmd_support(self):
        message = main.build_terminal_ready_message("codex")
        self.assertIn("CMD commands", message)
        self.assertIn("approval", message)

    def test_system_prompt_refusal_mentions_approval_gated_cmd_execution(self):
        summary = main.build_system_prompt_refusal()
        self.assertIn("approval-gated workspace CMD command execution", summary)

    def test_launcher_accepts_codex_menu_option(self):
        self.assertEqual(start.normalize_interface_choice("3"), "codex")
        self.assertEqual(start.normalize_interface_choice("codex"), "codex")

    def test_preview_validation_reports_compile_failures(self):
        preview_text = main.preview_file_edit(
            "broken.py",
            "def broken(:\n    pass\n",
            execution_context={"session_id": "preview-validation"},
        )
        self.assertIn("Validation:", preview_text)
        self.assertIn("compile: failed", preview_text.lower())

    def test_build_response_payload_extracts_thinking_block(self):
        payload = main.build_response_payload("<think>checking sources</think>Final answer")
        self.assertEqual(payload["thinking"], "checking sources")
        self.assertEqual(payload["response"], "Final answer")

    def test_build_response_payload_strips_orphan_think_closer(self):
        payload = main.build_response_payload("</think>\n\nBased on the search results, here is the answer.")
        self.assertEqual(payload["thinking"], "")
        self.assertEqual(payload["response"], "Based on the search results, here is the answer.")

    def test_symbol_lookup_reports_relationships(self):
        sample_file = self.workspace_root / "sample.py"
        sample_file.write_text(
            "def helper():\n"
            "    return 1\n\n"
            "def target():\n"
            "    return helper()\n\n"
            "def caller():\n"
            "    return target()\n",
            encoding="utf-8",
        )

        tool_call = main.plan_tool_call(
            "Who calls target in sample.py?",
            execution_context={"session_id": "symbol"},
            workflow_plan=[{"title": "Inspect symbol", "goal": "Find callers for target", "preferred_tools": ["inspect_code_symbol"]}],
            completed_workflow_steps=0,
        )
        self.assertEqual(tool_call["tool_name"], "inspect_code_symbol")
        self.assertTrue(tool_call["arguments"].get("include_relationships"))

        report = main.inspect_code_symbol("target", path="sample.py", include_references=True, include_relationships=True)
        self.assertIn("Call relationships:", report)
        self.assertIn("Callers:", report)
        self.assertIn("caller", report)
        self.assertIn("Callees:", report)
        self.assertIn("helper", report)

    def test_frontend_symbol_relationships_report_callers(self):
        sample_file = self.workspace_root / "component.tsx"
        sample_file.write_text(
            "export function helper() {\n"
            "  return 1;\n"
            "}\n\n"
            "export function target() {\n"
            "  return helper();\n"
            "}\n\n"
            "export function renderCard() {\n"
            "  return target();\n"
            "}\n",
            encoding="utf-8",
        )

        report = main.inspect_code_symbol("target", path="component.tsx", include_relationships=True)
        self.assertIn("Call relationships:", report)
        self.assertIn("renderCard", report)
        self.assertIn("helper", report)

    def test_css_usage_mapping_reports_frontend_usage(self):
        stylesheet = self.workspace_root / "styles.css"
        stylesheet.write_text(".hero {\n  color: red;\n}\n", encoding="utf-8")
        component_file = self.workspace_root / "Card.tsx"
        component_file.write_text(
            "export function Card() {\n"
            "  return <div className=\"hero\">Card</div>;\n"
            "}\n",
            encoding="utf-8",
        )

        report = main.inspect_code_symbol(".hero", path=".", include_relationships=True)
        self.assertIn("Style usages:", report)
        self.assertIn("Card.tsx", report)

    def test_long_term_memory_is_searchable(self):
        main.update_long_term_memory(
            "memory-session",
            "Call me Alex. This project uses FastAPI and React.",
            "We added a chat memory layer.",
        )

        results = main.search_conversation_memory("FastAPI React memory", execution_context={"session_id": "other"})
        self.assertIn("Project note", results)
        self.assertIn("FastAPI", results)
        self.assertIn("Session summary", results)

    def test_write_text_file_requires_approval(self):
        result = main.execute_tool(
            "write_text_file",
            {"path": "notes.txt", "content": "hello world"},
            execution_context={"session_id": "write-preview"},
        )
        self.assertIn("Pending edit preview:", result)
        self.assertFalse((self.workspace_root / "notes.txt").exists())

        preview_id = re.search(r"Pending edit preview:\s*(edit-\d+-[0-9a-f]{8})", result).group(1)
        apply_result = main.execute_tool(
            "apply_pending_file_edit",
            {"preview_id": preview_id},
            execution_context={"session_id": "write-preview"},
        )
        self.assertIn("Applied pending", apply_result)
        self.assertEqual((self.workspace_root / "notes.txt").read_text(encoding="utf-8"), "hello world")

    def test_create_directory_requires_approval(self):
        result = main.execute_tool(
            "create_directory",
            {"path": "src/newpkg"},
            execution_context={"session_id": "dir-preview"},
        )
        self.assertIn("Pending edit preview:", result)
        self.assertFalse((self.workspace_root / "src" / "newpkg").exists())

        preview_id = re.search(r"Pending edit preview:\s*(edit-\d+-[0-9a-f]{8})", result).group(1)
        main.execute_tool(
            "apply_pending_file_edit",
            {"preview_id": preview_id},
            execution_context={"session_id": "dir-preview"},
        )
        self.assertTrue((self.workspace_root / "src" / "newpkg").is_dir())

    @unittest.skipUnless(os.name == "nt", "CMD command previews are Windows-only")
    def test_run_cmd_command_requires_approval(self):
        result = main.execute_tool(
            "run_cmd_command",
            {"command": "echo hello from iguana", "path": "."},
            execution_context={"session_id": "cmd-preview"},
        )
        self.assertIn("Pending edit preview:", result)
        self.assertIn("Action: run cmd command", result)
        self.assertIn("Approval required", result)

        preview_id = re.search(r"Pending edit preview:\s*(edit-\d+-[0-9a-f]{8})", result).group(1)
        apply_result = main.execute_tool(
            "apply_pending_file_edit",
            {"preview_id": preview_id},
            execution_context={"session_id": "cmd-preview"},
        )
        self.assertIn("Executed approved command preview", apply_result)
        self.assertIn("Exit code: 0", apply_result)
        self.assertIn("hello from iguana", apply_result.lower())

    @unittest.skipUnless(shutil.which("git"), "git is not available")
    def test_git_workspace_inspect_reports_status(self):
        subprocess.run(["git", "init"], cwd=self.workspace_root, check=True, capture_output=True)
        sample_file = self.workspace_root / "sample.py"
        sample_file.write_text("print('hello')\n", encoding="utf-8")

        result = main.execute_tool(
            "git_workspace_inspect",
            {"path": ".", "include_diff": False, "include_history": False},
        )
        self.assertIn("Repository:", result)
        self.assertIn("Branch:", result)
        self.assertIn("sample.py", result)

    def test_run_project_validation_reports_python_compile_success(self):
        candidate_file = self.workspace_root / "good.py"
        candidate_file.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

        result = main.execute_tool(
            "run_project_validation",
            {"target": "good.py", "profile": "python"},
        )
        self.assertIn("Overall status: passed", result)
        self.assertIn("py_compile: passed", result)

    def test_manage_background_task_can_start_list_logs_and_stop(self):
        command = f'"{sys.executable}" -c "import time; print(\"bg-ready\", flush=True); time.sleep(30)"'
        start_result = main.execute_tool(
            "manage_background_task",
            {"action": "start", "command": command, "path": ".", "name": "bg-test"},
        )
        match = re.search(r"(task-\d+-[0-9a-f]{8})", start_result)
        self.assertIsNotNone(match)
        task_id = match.group(1)

        time.sleep(1.0)

        list_result = main.execute_tool(
            "manage_background_task",
            {"action": "list"},
        )
        self.assertIn(task_id, list_result)

        logs_result = main.execute_tool(
            "manage_background_task",
            {"action": "logs", "task_id": task_id},
        )
        self.assertIn("Task:", logs_result)
        self.assertIn("bg-ready", logs_result)

        stop_result = main.execute_tool(
            "manage_background_task",
            {"action": "stop", "task_id": task_id},
        )
        self.assertIn("Stopped background task", stop_result)

    def test_poll_background_task_updates_reports_running_task(self):
        command = f'"{sys.executable}" -c "import time; print(\"poll-ready\", flush=True); time.sleep(30)"'
        start_result = main.execute_tool(
            "manage_background_task",
            {"action": "start", "command": command, "path": ".", "name": "poll-test"},
        )
        task_id = re.search(r"(task-\d+-[0-9a-f]{8})", start_result).group(1)
        time.sleep(1.0)

        poll_result = main.poll_background_task_updates()
        self.assertIn(task_id, poll_result["snapshot"])
        self.assertTrue(any(update.get("task_id") == task_id for update in poll_result["updates"]))

        main.execute_tool(
            "manage_background_task",
            {"action": "stop", "task_id": task_id},
        )

    def test_assistant_turn_emits_background_poll_events(self):
        emitted_events = []

        def poll_updates(previous_snapshot):
            if previous_snapshot:
                return {"snapshot": previous_snapshot, "updates": []}
            return {
                "snapshot": {"task-123": {"status": "running", "log_excerpt": "40%"}},
                "updates": [
                    {
                        "tool_name": "manage_background_task",
                        "status": "background-update",
                        "arguments": {"action": "poll", "task_id": "task-123"},
                        "activity": "Background task task-123 [running] build | 40%",
                        "task_id": "task-123",
                        "task_status": "running",
                    }
                ],
            }

        result = core_run_assistant_turn_detailed(
            [{"role": "user", "content": "Any updates?"}],
            tool_event_callback=emitted_events.append,
            max_tool_steps=1,
            max_workflow_tool_steps=1,
            detect_malicious_request_category_fn=lambda _message: None,
            is_system_prompt_question_fn=lambda _message: False,
            build_system_prompt_refusal_fn=lambda: "",
            is_app_version_question_fn=lambda _message: False,
            build_app_version_response_fn=lambda: "",
            build_malicious_request_refusal_fn=lambda _category: "",
            is_coding_request_fn=lambda _message: False,
            generate_coding_response_fn=lambda _messages, _user_message: "",
            build_augmented_messages_fn=lambda messages, *_args, **_kwargs: messages,
            should_use_workflow_planner_fn=lambda _message: False,
            build_workflow_plan_fn=lambda *_args, **_kwargs: [],
            plan_tool_call_fn=lambda *_args, **_kwargs: None,
            generate_response_text_fn=lambda _messages: "All clear.",
            parse_tool_call_fn=lambda _response_text: None,
            infer_tool_call_from_response_text_fn=lambda _response_text, _user_message: None,
            normalize_final_response_fn=lambda response_text: response_text,
            get_primary_tool_used_fn=lambda _tool_trace: None,
            filter_seen_tool_call_fn=lambda planned_tool_call, _seen: planned_tool_call,
            show_tool_status_fn=lambda *_args, **_kwargs: None,
            execute_planned_tool_call_fn=lambda *_args, **_kwargs: [],
            answer_from_tool_result_fn=lambda _messages, _tool_name, _tool_result: _tool_result,
            advance_workflow_progress_fn=lambda _traces, _workflow_plan, completed: completed,
            append_tool_exchanges_fn=lambda messages, _planned_tool_call, _tool_traces: messages,
            emit_tool_event_fn=main.emit_tool_event,
            poll_background_task_updates_fn=poll_updates,
        )

        self.assertEqual(result["response_text"], "All clear.")
        self.assertTrue(any(event.get("status") == "background-update" for event in emitted_events))
        self.assertIn("task-123", emitted_events[0].get("activity", ""))

    def test_assistant_turn_returns_ascii_tool_result_directly(self):
        ascii_result = main.execute_tool(
            "ascii_artwork",
            {"prompt": "dragon", "style": "auto", "width": 48},
            execution_context={"session_id": "dragon-direct-answer"},
        )

        result = core_run_assistant_turn_detailed(
            [{"role": "user", "content": "Generate an image of a dragon"}],
            max_tool_steps=1,
            max_workflow_tool_steps=1,
            detect_malicious_request_category_fn=lambda _message: None,
            is_system_prompt_question_fn=lambda _message: False,
            build_system_prompt_refusal_fn=lambda: "",
            is_app_version_question_fn=lambda _message: False,
            build_app_version_response_fn=lambda: "",
            build_malicious_request_refusal_fn=lambda _category: "",
            is_coding_request_fn=lambda _message: False,
            generate_coding_response_fn=lambda _messages, _user_message: "",
            build_augmented_messages_fn=lambda messages, *_args, **_kwargs: messages,
            should_use_workflow_planner_fn=lambda _message: False,
            build_workflow_plan_fn=lambda *_args, **_kwargs: [],
            plan_tool_call_fn=lambda *_args, **_kwargs: {
                "tool_name": "ascii_artwork",
                "arguments": {"prompt": "dragon", "style": "auto", "width": 48},
            },
            generate_response_text_fn=lambda _messages: "BROKEN ASCII RESPONSE",
            parse_tool_call_fn=lambda _response_text: None,
            infer_tool_call_from_response_text_fn=lambda _response_text, _user_message: None,
            normalize_final_response_fn=lambda response_text: response_text,
            get_primary_tool_used_fn=lambda traces: traces[-1]["tool_name"] if traces else None,
            filter_seen_tool_call_fn=lambda planned_tool_call, _seen: planned_tool_call,
            show_tool_status_fn=lambda *_args, **_kwargs: None,
            execute_planned_tool_call_fn=lambda planned_tool_call, **_kwargs: [
                {
                    "tool_name": planned_tool_call["tool_name"],
                    "status": "ok",
                    "arguments": planned_tool_call["arguments"],
                    "result": ascii_result,
                }
            ],
            answer_from_tool_result_fn=main.answer_from_tool_result,
            advance_workflow_progress_fn=lambda _traces, _workflow_plan, completed: completed,
            append_tool_exchanges_fn=main.append_tool_exchanges,
            emit_tool_event_fn=main.emit_tool_event,
            poll_background_task_updates_fn=lambda _previous_snapshot: {"snapshot": {}, "updates": []},
        )

        self.assertEqual(result["response_text"], ascii_result)
        self.assertEqual(result["tool_used"], "ascii_artwork")
        self.assertIn("ASCII artwork for: dragon", result["response_text"])

    def test_workflow_progress_respects_preferred_tools(self):
        workflow_plan = [
            {"title": "Inspect symbol", "goal": "Find callers for target", "preferred_tools": ["inspect_code_symbol"]},
            {"title": "Search memory", "goal": "Check previous work", "preferred_tools": ["search_conversation_memory"]},
        ]

        unchanged_progress = main.advance_workflow_progress(
            [{"tool_name": "mid_search", "status": "ok"}],
            workflow_plan,
            0,
        )
        self.assertEqual(unchanged_progress, 0)

        advanced_progress = main.advance_workflow_progress(
            [{"tool_name": "inspect_code_symbol", "status": "ok"}],
            workflow_plan,
            0,
        )
        self.assertEqual(advanced_progress, 1)

    def test_retrieval_context_bundles_include_docs_memory_and_recent_actions(self):
        code_file = self.workspace_root / "component.tsx"
        code_file.write_text(
            "export function HeroCard() {\n"
            "  return <section className=\"hero\">Hello</section>;\n"
            "}\n",
            encoding="utf-8",
        )
        readme_file = self.workspace_root / "README.md"
        readme_file.write_text(
            "# Project\n\nThe hero component renders the main card for the UI.\n",
            encoding="utf-8",
        )
        main.update_long_term_memory(
            "bundle-session",
            "Remember that the project uses FastAPI for the backend and React for the UI.",
            "We recently inspected the hero component.",
        )
        messages = [
            {"role": "system", "content": "system"},
            {
                "role": "assistant",
                "content": "done",
                "tool_trace": [
                    {
                        "activity": "Semantic code search: hero component | Matches: component.tsx",
                        "status": "ok",
                    }
                ],
            },
        ]

        context_message = main.build_retrieval_context_message(
            messages,
            "Remember the hero component logic from the README and previous FastAPI work in this project.",
            execution_context={"session_id": "another-session"},
        )
        self.assertIn("Retrieved context bundles:", context_message)
        self.assertIn("[Topic Dossier", context_message)
        self.assertIn("Coverage:", context_message)
        self.assertIn("Workspace Knowledge:", context_message)
        self.assertIn("Documentation:", context_message)
        self.assertIn("Memory:", context_message)
        self.assertIn("Recent Actions:", context_message)

    def test_retrieve_workspace_context_builds_knowledge_cards(self):
        code_file = self.workspace_root / "component.tsx"
        code_file.write_text(
            "export function HeroCard() {\n"
            "  return renderHero();\n"
            "}\n\n"
            "function renderHero() {\n"
            "  return <section className=\"hero\">Hello</section>;\n"
            "}\n",
            encoding="utf-8",
        )
        app_file = self.workspace_root / "app.tsx"
        app_file.write_text(
            "export function App() {\n"
            "  return HeroCard();\n"
            "}\n",
            encoding="utf-8",
        )

        context_text = main.retrieve_workspace_context("hero component")
        self.assertIn("Relevant workspace knowledge:", context_text)
        self.assertIn("File: component.tsx", context_text)
        self.assertIn("Role: React component module", context_text)
        self.assertIn("Summary:", context_text)
        self.assertIn("Vector similarity:", context_text)
        self.assertIn("Semantic terms:", context_text)
        self.assertIn("Key symbols:", context_text)
        self.assertIn("HeroCard", context_text)
        self.assertIn("Symbol graph:", context_text)
        self.assertIn("Callees:", context_text)
        self.assertIn("Callers:", context_text)
        self.assertIn("Related files:", context_text)
        self.assertIn("Evidence:", context_text)

    def test_semantic_index_persists_summaries_and_symbol_graph_data(self):
        code_file = self.workspace_root / "component.tsx"
        code_file.write_text(
            "export function HeroCard() {\n"
            "  return renderHero();\n"
            "}\n\n"
            "function renderHero() {\n"
            "  return 'hero';\n"
            "}\n",
            encoding="utf-8",
        )

        indexed_files = main.get_workspace_semantic_index()
        indexed_entry = indexed_files["component.tsx"]
        self.assertIn("summary", indexed_entry)
        self.assertIn("semantic_terms", indexed_entry)
        self.assertIn("embedding_model", indexed_entry)
        self.assertIn("embedding_vector", indexed_entry)
        self.assertIn("symbol_definitions", indexed_entry)
        self.assertIn("symbol_relationships", indexed_entry)
        self.assertIn("HeroCard", indexed_entry["summary"])
        self.assertEqual(indexed_entry["embedding_model"], "hash64-v1")
        self.assertTrue(any(abs(component) > 0 for component in indexed_entry["embedding_vector"]))
        self.assertTrue(any(definition.get("qualname") == "HeroCard" for definition in indexed_entry["symbol_definitions"]))
        self.assertTrue(any("renderHero" in relationship.get("calls", []) for relationship in indexed_entry["symbol_relationships"]))

    def test_retrieve_workspace_context_includes_import_and_inheritance_graph_edges(self):
        (self.workspace_root / "base.py").write_text(
            "class BaseCard:\n"
            "  pass\n",
            encoding="utf-8",
        )
        (self.workspace_root / "helpers.py").write_text(
            "def render_hero():\n"
            "  return 'hero'\n",
            encoding="utf-8",
        )
        (self.workspace_root / "component.py").write_text(
            "from base import BaseCard\n"
            "from helpers import render_hero\n\n"
            "class HeroCard(BaseCard):\n"
            "  def draw(self):\n"
            "    return render_hero()\n",
            encoding="utf-8",
        )
        (self.workspace_root / "app.py").write_text(
            "from component import HeroCard\n\n"
            "def mount():\n"
            "  return HeroCard()\n",
            encoding="utf-8",
        )
        (self.workspace_root / "special.py").write_text(
            "from component import HeroCard\n\n"
            "class PromoHero(HeroCard):\n"
            "  pass\n",
            encoding="utf-8",
        )

        context_text = main.retrieve_workspace_context("HeroCard render base promo")
        self.assertIn("File: component.py", context_text)
        self.assertIn("Imports:", context_text)
        self.assertIn("BaseCard", context_text)
        self.assertIn("render_hero", context_text)
        self.assertIn("Imported by:", context_text)
        self.assertIn("app.py", context_text)
        self.assertIn("Inherits:", context_text)
        self.assertIn("Inherited by:", context_text)
        self.assertIn("special.py", context_text)

    def test_retrieval_context_reuses_cached_topic_dossiers(self):
        code_file = self.workspace_root / "component.tsx"
        code_file.write_text(
            "export function HeroCard() {\n"
            "  return <section className=\"hero\">Hello</section>;\n"
            "}\n",
            encoding="utf-8",
        )
        readme_file = self.workspace_root / "README.md"
        readme_file.write_text(
            "# Project\n\nThe hero component renders the main card for the UI.\n",
            encoding="utf-8",
        )
        main.update_long_term_memory(
            "bundle-session-cache",
            "Remember that the project uses FastAPI for the backend and React for the UI.",
            "We recently inspected the hero component.",
        )
        messages = [
            {"role": "system", "content": "system"},
            {
                "role": "assistant",
                "content": "done",
                "tool_trace": [
                    {
                        "activity": "Semantic code search: hero component | Matches: component.tsx",
                        "status": "ok",
                    }
                ],
            },
        ]

        first_context = main.build_retrieval_context_message(
            messages,
            "Remember the hero component logic from the README and previous FastAPI work in this project.",
            execution_context={"session_id": "cache-session"},
        )
        second_context = main.build_retrieval_context_message(
            messages,
            "Remember the hero component logic from the README and previous FastAPI work in this project.",
            execution_context={"session_id": "cache-session"},
        )

        self.assertIn("[Topic Dossier", first_context)
        self.assertNotIn("cached]", first_context)
        self.assertTrue(main.TOPIC_DOSSIER_CACHE_FILE.is_file())
        self.assertIn("[Topic Dossier", second_context)
        self.assertIn("cached]", second_context)

    def test_retrieve_documentation_context_builds_section_cards(self):
        readme_file = self.workspace_root / "README.md"
        readme_file.write_text(
            "# Project\n\n"
            "## Hero Component\n"
            "The hero component renders the main card for the UI.\n\n"
            "## Backend\n"
            "FastAPI powers the API layer.\n",
            encoding="utf-8",
        )

        context_text = main.retrieve_documentation_context("hero component")
        self.assertIn("Relevant documentation knowledge:", context_text)
        self.assertIn("Document: README.md", context_text)
        self.assertIn("Relevant sections:", context_text)
        self.assertIn("Hero Component", context_text)
        self.assertIn("The hero component renders the main card for the UI.", context_text)

    def test_api_requires_valid_key(self):
        client = TestClient(api.app)

        unauthenticated = client.get("/api/health")
        self.assertEqual(unauthenticated.status_code, 401)
        self.assertEqual(unauthenticated.headers.get("www-authenticate"), "Bearer")

        authenticated = client.get(
            "/api/health",
            headers={"Authorization": "Bearer regression-suite-api-key"},
        )
        self.assertEqual(authenticated.status_code, 200)
        self.assertTrue(authenticated.json()["auth_required"])

    def test_api_responses_include_security_headers(self):
        client = TestClient(api.app)
        response = client.get(
            "/api/health",
            headers={"Authorization": "Bearer regression-suite-api-key"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(response.headers.get("x-frame-options"), "DENY")
        self.assertEqual(response.headers.get("referrer-policy"), "no-referrer")

    def test_build_augmented_messages_emphasizes_existing_tool_results(self):
        messages = [
            {"role": "system", "content": main.build_system_prompt()},
            {"role": "user", "content": "What is the current price of silver?"},
            {
                "role": "assistant",
                "content": '{"tool_name": "web_search", "arguments": {"query": "current price of silver"}}',
            },
            {
                "role": "system",
                "content": "TOOL_RESULT for web_search: Search results for 'current price of silver':\n1. Direct answer: Silver is trading at $31.42 per ounce.",
            },
        ]

        augmented_messages = main.build_augmented_messages(
            messages,
            "What is the current price of silver?",
            remaining_steps=0,
            force_direct_answer=True,
        )

        system_messages = [message["content"] for message in augmented_messages if message["role"] == "system"]
        self.assertTrue(any("If a successful TOOL_RESULT contains the requested facts" in message for message in system_messages))
        self.assertTrue(any("Do not claim that you cannot access" in message for message in system_messages))


if __name__ == "__main__":
    unittest.main(verbosity=2)