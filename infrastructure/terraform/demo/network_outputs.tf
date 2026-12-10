# B의 EKS, ALB 코드가 참조할 네트워크 값. 같은 루트 모듈에서는 리소스를 직접 참조해도 된다.
output "vpc_id" {
  description = "VPC ID"
  value       = aws_vpc.main.id
}

output "vpc_cidr" {
  description = "VPC CIDR (보안그룹 규칙 등에서 사용)"
  value       = aws_vpc.main.cidr_block
}

output "availability_zones" {
  description = "사용한 AZ 2개 (서브넷 목록과 같은 순서)"
  value       = local.azs
}

output "public_subnet_ids" {
  description = "public subnet ID 목록 (AZ 순서, ALB용)"
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "private subnet ID 목록 (AZ 순서, EKS 클러스터와 노드용)"
  value       = aws_subnet.private[*].id
}

output "nat_gateway_id" {
  description = "단일 NAT Gateway ID"
  value       = aws_nat_gateway.main.id
}

output "nat_public_ip" {
  description = "NAT Gateway 공인 IP (외부 API 허용 목록이 필요할 때 사용)"
  value       = aws_eip.nat.public_ip
}
