import torch

print("device", torch.cuda.get_device_name(0), torch.cuda.get_device_capability(0))
print("arch_list", torch.cuda.get_arch_list())
x = torch.randn(1024, 1024, device="cuda")
print("matmul_ok", float((x @ x).sum().isfinite()))
conv = torch.nn.Conv2d(3, 8, 3).cuda()
print("conv_ok", tuple(conv(torch.randn(1, 3, 64, 64, device="cuda")).shape))
