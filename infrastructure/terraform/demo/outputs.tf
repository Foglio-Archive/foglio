# 공통 출력. 네트워크 출력은 A의 network_outputs.tf에 있다.
output "aws_region" {
  description = "AWS 리전"
  value       = var.aws_region
}

output "cluster_name" {
  description = "EKS 클러스터 이름"
  value       = var.cluster_name
}
