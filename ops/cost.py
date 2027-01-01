"""Sydney on-demand infrastructure subtotal. See ops/README.md for omissions."""
from argparse import ArgumentParser

p = ArgumentParser()
p.add_argument("--hours", type=int, default=730)
p.add_argument("--tasks", type=int, default=4)
p.add_argument("--multi-az", action="store_true")
a = p.parse_args()
if not 0 < a.hours <= 744 or a.tasks < 1:
    p.error("Expected 1..744 hours and a positive total task count")

# AWS regional rate-card SKUs (Linux x86, on demand, Sydney).
# ECS MMQG9GMCKV4JUBKW, RWBFR84TYF5JT44P. EC2 ZJF5Q3KWKS8VD3X2, NUKV5QPTHVFBW7DE.
# RDS MGQEJQ9TZUN7KB8H, 7BNNBY7JBGFA8ZQJ, XVCEBKZQD46QGPYP, 26GFBMYETW3FNUDC.
# Redis 8U9XHAW8CAW3JNBY. ELB M84CYHYUVJ4USFHD. IPv4 JZP2PURP9VVQ96GH.
hourly = {
    "Fargate": a.tasks * (0.25 * 0.04856 + 0.5 * 0.00532),
    "EC2 t3.small": 0.0264,
    "RDS t4g.micro": 0.051 if a.multi_az else 0.025,
    "RDS gp3 20GB": 20 * (0.276 if a.multi_az else 0.138) / 730,
    "Redis t4g.micro": 0.024,
    "ALB": 0.0252,
    "NAT gateway": 0.059,
    "3 public IPv4": 3 * 0.005,
}
for name, rate in hourly.items():
    print(f"{name:20s} {a.hours * rate:8.2f}")
print(f"Partial estimate USD {a.hours * sum(hourly.values()):8.2f}")
