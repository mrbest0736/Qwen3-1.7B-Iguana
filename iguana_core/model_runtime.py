import contextlib
import importlib.util
import io
import re
import warnings
from importlib.metadata import PackageNotFoundError, version

import torch
from huggingface_hub import snapshot_download
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig


def parse_version_tuple(raw_version):
    numeric_parts = []
    for part in raw_version.split("."):
        match = re.match(r"(\d+)", part)
        if not match:
            break
        numeric_parts.append(int(match.group(1)))

    while len(numeric_parts) < 3:
        numeric_parts.append(0)

    return tuple(numeric_parts[:3])


def ensure_transformers_supports_qwen3(model_name, min_transformers_version):
    required_version = ".".join(str(part) for part in min_transformers_version)

    try:
        installed_version = version("transformers")
    except PackageNotFoundError as error:
        raise RuntimeError(
            f"The transformers package is not installed. Install transformers>=4.51.0 to use {model_name}."
        ) from error

    if parse_version_tuple(installed_version) < min_transformers_version:
        raise RuntimeError(
            f"transformers>={required_version} is required for {model_name}, but {installed_version} is installed."
        )


def ensure_cuda_is_available():
    torch_version = getattr(torch, "__version__", "unknown")
    cuda_built = torch.version.cuda or "None"

    if not torch.cuda.is_available():
        if cuda_built == "None":
            raise RuntimeError(
                "GPU execution is required for this project, but the current torch install is CPU-only. "
                f"Detected torch={torch_version}, cuda_built={cuda_built}. Install a CUDA-enabled torch build, then run main.py again."
            )

        raise RuntimeError(
            "GPU execution is required for this project, but torch could not access CUDA at runtime. "
            f"Detected torch={torch_version}, cuda_built={cuda_built}. Check your NVIDIA driver and CUDA-compatible torch install."
        )


def get_preferred_torch_dtype():
    if torch.cuda.is_available():
        if torch.cuda.is_bf16_supported():
            return torch.bfloat16
        return torch.float16

    return torch.float32


def has_bitsandbytes_support():
    return importlib.util.find_spec("bitsandbytes") is not None


def has_local_model_files(model_dir, required_model_files):
    return all((model_dir / filename).exists() for filename in required_model_files)


@contextlib.contextmanager
def suppress_external_output():
    stdout_buffer = io.StringIO()
    stderr_buffer = io.StringIO()
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=r".*local_dir_use_symlinks.*deprecated.*",
        )
        warnings.filterwarnings(
            "ignore",
            message=r".*cache-system uses symlinks by default.*",
        )
        with contextlib.redirect_stdout(stdout_buffer), contextlib.redirect_stderr(stderr_buffer):
            yield


def ensure_local_model_files(model_dir, model_name, *, required_model_files):
    if has_local_model_files(model_dir, required_model_files):
        return model_dir

    model_dir.mkdir(parents=True, exist_ok=True)
    with suppress_external_output():
        snapshot_download(
            repo_id=model_name,
            local_dir=model_dir,
        )
    return model_dir


def should_use_4bit_quantization(*, has_bitsandbytes_support_fn=None):
    bitsandbytes_support_fn = has_bitsandbytes_support_fn or has_bitsandbytes_support
    return torch.cuda.is_available() and bitsandbytes_support_fn()


def build_quantization_config(*, get_preferred_torch_dtype_fn=None):
    preferred_torch_dtype_fn = get_preferred_torch_dtype_fn or get_preferred_torch_dtype
    compute_dtype = preferred_torch_dtype_fn()
    return BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=compute_dtype,
    )


def build_model_load_kwargs(
    *,
    get_preferred_torch_dtype_fn=None,
    should_use_4bit_quantization_fn=None,
    build_quantization_config_fn=None,
):
    preferred_torch_dtype_fn = get_preferred_torch_dtype_fn or get_preferred_torch_dtype
    quantization_enabled_fn = should_use_4bit_quantization_fn or should_use_4bit_quantization
    quantization_config_fn = build_quantization_config_fn or build_quantization_config
    torch_dtype = preferred_torch_dtype_fn()

    if torch.cuda.is_available():
        load_kwargs = {
            "torch_dtype": torch_dtype,
            "device_map": {"": "cuda:0"},
            "low_cpu_mem_usage": True,
        }

        if quantization_enabled_fn():
            load_kwargs["quantization_config"] = quantization_config_fn()

        return load_kwargs

    return {
        "torch_dtype": torch_dtype,
        "low_cpu_mem_usage": True,
    }


def load_model(
    model_source,
    *,
    build_model_load_kwargs_fn,
    suppress_external_output_fn,
    model_name,
):
    try:
        with suppress_external_output_fn():
            return AutoModelForCausalLM.from_pretrained(
                model_source,
                **build_model_load_kwargs_fn(),
            )
    except RuntimeError as error:
        lowered_message = str(error).lower()
        if torch.cuda.is_available() and "bitsandbytes" in lowered_message:
            raise RuntimeError(
                "4-bit GPU loading was selected, but bitsandbytes failed to initialize. "
                "Reinstall bitsandbytes or remove it to fall back to standard GPU loading."
            ) from error
        if torch.cuda.is_available() and any(
            marker in lowered_message
            for marker in ("out of memory", "cuda out of memory", "cublas", "alloc")
        ):
            raise RuntimeError(
                f"{model_name} was configured to run fully on the GPU, but the available VRAM was not enough. "
                "Close other GPU-heavy apps or switch to a smaller/quantized model."
            ) from error
        raise


def get_runtime_device_summary(
    *,
    should_use_4bit_quantization_fn=None,
    get_preferred_torch_dtype_fn=None,
):
    quantization_enabled_fn = should_use_4bit_quantization_fn or should_use_4bit_quantization
    preferred_torch_dtype_fn = get_preferred_torch_dtype_fn or get_preferred_torch_dtype
    device_name = torch.cuda.get_device_name(0)
    if quantization_enabled_fn():
        return f"Using GPU: {device_name} (4-bit nf4)"

    torch_dtype = preferred_torch_dtype_fn()
    return f"Using GPU: {device_name} ({str(torch_dtype).replace('torch.', '')})"


def print_runtime_configuration(*, get_runtime_device_summary_fn, has_bitsandbytes_support_fn):
    print(get_runtime_device_summary_fn(), flush=True)
    if torch.cuda.is_available() and not has_bitsandbytes_support_fn():
        print(
            "bitsandbytes not detected; using standard GPU precision instead of 4-bit quantization.",
            flush=True,
        )


def initialize_model_runtime(
    skip_model_load,
    *,
    ensure_cuda_is_available_fn,
    ensure_local_model_files_fn,
    suppress_external_output_fn,
    load_model_fn,
    print_runtime_configuration_fn,
):
    if skip_model_load:
        return None, None, None

    ensure_cuda_is_available_fn()
    model_source = ensure_local_model_files_fn()
    with suppress_external_output_fn():
        tokenizer = AutoTokenizer.from_pretrained(model_source)
    model = load_model_fn(model_source)
    print_runtime_configuration_fn()

    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    return model_source, tokenizer, model


def build_model_inputs(messages, *, tokenizer, model):
    if getattr(tokenizer, "chat_template", None):
        template_kwargs = {
            "tokenize": True,
            "add_generation_prompt": True,
            "return_dict": True,
            "return_tensors": "pt",
        }

        try:
            return tokenizer.apply_chat_template(
                messages,
                enable_thinking=True,
                **template_kwargs,
            ).to(model.device)
        except TypeError:
            prompt = tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
            )
            return tokenizer(
                prompt,
                return_tensors="pt",
                add_special_tokens=False,
            ).to(model.device)

    lines = []
    for message in messages:
        role = message["role"].capitalize()
        lines.append(f"{role}: {message['content']}")
    lines.append("Assistant:")
    prompt = "\n".join(lines)
    return tokenizer(prompt, return_tensors="pt").to(model.device)


def generate_response_text(
    messages,
    *,
    model,
    tokenizer,
    max_new_tokens,
    temperature,
    top_p,
    build_model_inputs_fn=None,
):
    if model is None or tokenizer is None:
        raise RuntimeError(
            "The Iguana model runtime is disabled. Unset IGUANA_SKIP_MODEL_LOAD to generate responses."
        )

    model_inputs_fn = build_model_inputs_fn or build_model_inputs
    inputs = model_inputs_fn(messages, tokenizer=tokenizer, model=model)
    generation_kwargs = {
        **inputs,
        "max_new_tokens": max_new_tokens,
        "do_sample": True,
        "temperature": temperature,
        "top_p": top_p,
        "pad_token_id": tokenizer.eos_token_id,
    }
    outputs = model.generate(**generation_kwargs)
    prompt_length = inputs["input_ids"].shape[-1]
    generated_ids = outputs[0][prompt_length:]
    return tokenizer.decode(generated_ids, skip_special_tokens=True).strip()