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
