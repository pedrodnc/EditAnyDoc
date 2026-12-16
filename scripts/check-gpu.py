"""Verify real CUDA operations in the isolated PyTorch environment."""

import json
from time import perf_counter

import torch

MIB = 1024**2
assert torch.cuda.is_available()
name = torch.cuda.get_device_name()
capability = torch.cuda.get_device_capability()
architectures = torch.cuda.get_arch_list()
assert "5060 Ti" in name and capability == (12, 0) and "sm_120" in architectures
torch.manual_seed(3)
a = torch.randn(1024, 1024)
b = torch.randn(1024, 1024)
free, total = torch.cuda.mem_get_info()
torch.cuda.reset_peak_memory_stats()
matrix = a.cuda() @ b.cuda()
torch.testing.assert_close(matrix.cpu(), a @ b, rtol=0.005, atol=0.002)
network = (
    torch.nn.Sequential(
        torch.nn.Conv2d(3, 32, 3, padding=1), torch.nn.GELU(), torch.nn.Conv2d(32, 3, 3, padding=1)
    )
    .eval()
    .cuda()
)
data = torch.rand(1, 3, 768, 1024, device="cuda")
with torch.inference_mode():
    reference = network(data)
    torch.cuda.synchronize()
    start = perf_counter()
    for _ in range(30):
        result = network(data)
        torch.testing.assert_close(result, reference, rtol=0, atol=0)
    torch.cuda.synchronize()
    elapsed = perf_counter() - start
assert torch.isfinite(reference).all().item()
print(
    json.dumps(
        {
            "torch": torch.__version__,
            "cuda": torch.version.cuda,
            "cudnn": torch.backends.cudnn.version(),
            "device": name,
            "capability": capability,
            "architectures": architectures,
            "free_mib": free // MIB,
            "total_mib": total // MIB,
            "allocated_mib": round(torch.cuda.max_memory_allocated() / MIB, 2),
            "reserved_mib": round(torch.cuda.max_memory_reserved() / MIB, 2),
            "repeat_ms": round(elapsed * 1000 / 30, 2),
        }
    )
)
