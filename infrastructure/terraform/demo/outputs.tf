# 공통 출력. 네트워크 출력은 A의 network_outputs.tf에 있다.
output "aws_region" {
  description = "AWS 리전"
  value       = var.aws_region
}

output "cluster_name" {
  description = "EKS 클러스터 이름"
  value       = var.cluster_name
}

output "eks_cluster_role_arn" {
  description = "EKS Auto Mode 클러스터 Role ARN"
  value       = aws_iam_role.eks_cluster.arn
}

output "eks_node_role_arn" {
  description = "EKS Auto Mode 노드 Role ARN"
  value       = aws_iam_role.eks_node.arn
}

output "ai_pod_role_arn" {
  description = "foglio/foglio-ai ServiceAccount용 Pod Identity Role ARN"
  value       = aws_iam_role.ai_pod.arn
}

output "web_pod_role_arn" {
  description = "foglio/foglio-web ServiceAccount용 Pod Identity Role ARN"
  value       = aws_iam_role.web_pod.arn
}

output "web_ses_permission_configured" {
  description = "Web Pod Role에 SES SendEmail 권한이 붙었는지 여부(false면 SES 미구성)"
  value       = local.web_ses_enabled
}

output "ecr_repository_urls" {
  description = "ECR 저장소 이름별 URL"
  value       = { for k, r in aws_ecr_repository.app : k => r.repository_url }
}

output "ecr_repository_arns" {
  description = "ECR 저장소 이름별 ARN"
  value       = { for k, r in aws_ecr_repository.app : k => r.arn }
}

output "eks_cluster_arn" {
  description = "EKS 클러스터 ARN"
  value       = aws_eks_cluster.main.arn
}

output "eks_cluster_endpoint" {
  description = "EKS API endpoint"
  value       = aws_eks_cluster.main.endpoint
}

output "eks_cluster_version" {
  description = "EKS Kubernetes 버전"
  value       = aws_eks_cluster.main.version
}

output "eks_public_endpoint_enabled" {
  description = "public endpoint 사용 여부(관리자 공인 IP 미확정이면 false)"
  value       = aws_eks_cluster.main.vpc_config[0].endpoint_public_access
}

output "pod_identity_association_ids" {
  description = "Pod Identity association ID"
  value = {
    "foglio/foglio-ai"  = aws_eks_pod_identity_association.ai.association_id
    "foglio/foglio-web" = aws_eks_pod_identity_association.web.association_id
  }
}
