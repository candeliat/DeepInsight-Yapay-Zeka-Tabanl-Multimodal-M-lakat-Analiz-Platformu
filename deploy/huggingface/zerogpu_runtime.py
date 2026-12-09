"""Keep Whisper's optional sparse alignment metadata out of CUDA emulation.

Whisper word timestamps are disabled in this probe. Its sparse alignment_heads
buffer can stay on CPU; ZeroGPU cannot snapshot sparse storage at startup.
"""


def move_whisper_to_cuda(model):
    alignment = model.alignment_heads
    model.alignment_heads = None
    try:
        model.to("cuda")
    finally:
        model.alignment_heads = alignment
    return model
