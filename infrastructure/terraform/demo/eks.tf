# B(FGL-13) EKS Auto Mode 클러스터와 관리자 Access Entry.
# Auto Mode가 노드, ALB, EBS CSI, Pod Identity Agent를 내장 관리하므로 Managed Node Group,
# Karpenter, AWS Load Balancer Controller, EBS CSI Driver 애드온을 따로 만들지 않는다.
# NodePool 용량 상한(workload 4 vCPU / 16 GiB)은 Kubernetes 리소스라서 Argo CD manifest로 관리한다.

locals {
  eks_cluster_log_types = ["api", "audit", "authenticator"]
}

# 제어 평면 로그 그룹을 먼저 만들어 보존기간 7일을 적용한다(EKS가 만들면 무기한 보존).
resource "aws_cloudwatch_log_group" "eks" {
  name              = "/aws/eks/${var.cluster_name}/cluster"
  retention_in_days = 7
}

resource "aws_eks_cluster" "main" {
  name     = var.cluster_name
  version  = var.kubernetes_version
  role_arn = aws_iam_role.eks_cluster.arn

  # Auto Mode 필수: 기본 애드온(vpc-cni, kube-proxy, coredns)을 자체 관리로 설치하지 않는다.
  bootstrap_self_managed_addons = false

  access_config {
    authentication_mode = "API"
    # 생성자 자동 관리자 대신 아래 Access Entry로 명시 관리한다.
    bootstrap_cluster_creator_admin_permissions = false
  }

  compute_config {
    enabled       = true
    node_pools    = ["general-purpose", "system"]
    node_role_arn = aws_iam_role.eks_node.arn
  }

  kubernetes_network_config {
    elastic_load_balancing {
      enabled = true
    }
  }

  storage_config {
    block_storage {
      enabled = true
    }
  }

  vpc_config {
    subnet_ids              = aws_subnet.private[*].id
    endpoint_private_access = true
    # 관리자 공인 IP가 정해지기 전에는 public endpoint를 끈다(0.0.0.0/0 금지).
    endpoint_public_access = length(var.eks_public_access_cidrs) > 0
    public_access_cidrs    = length(var.eks_public_access_cidrs) > 0 ? var.eks_public_access_cidrs : null
  }

  # 표준 지원 종료 후 연장 지원 요금(시간당 0.60 USD)이 붙지 않도록 STANDARD로 고정한다.
  upgrade_policy {
    support_type = "STANDARD"
  }

  enabled_cluster_log_types = local.eks_cluster_log_types

  depends_on = [
    aws_iam_role_policy_attachment.eks_cluster,
    aws_iam_role_policy_attachment.eks_node,
    aws_cloudwatch_log_group.eks,
  ]
}

# ---------------------------------------------------------------------------
# Access Entry
# ---------------------------------------------------------------------------
# B 관리자: 클러스터 전체 관리자(Argo CD, CRD, Secret 주입).
resource "aws_eks_access_entry" "b_admin" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = var.b_admin_principal_arn
}

resource "aws_eks_access_policy_association" "b_admin" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_eks_access_entry.b_admin.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }
}

# A(foglio-hyeji): 클러스터 전체 조회 + foglio, monitoring namespace 편집(port-forward 포함).
# Prometheus/Grafana의 CRD, ClusterRole은 Argo CD Monitoring Application이 설치하므로
# A에게 클러스터 관리자 권한을 주지 않는다.
resource "aws_eks_access_entry" "a_operator" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = var.a_operator_principal_arn
}

resource "aws_eks_access_policy_association" "a_view" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_eks_access_entry.a_operator.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSAdminViewPolicy"

  access_scope {
    type = "cluster"
  }
}

resource "aws_eks_access_policy_association" "a_edit" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_eks_access_entry.a_operator.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSEditPolicy"

  access_scope {
    type       = "namespace"
    namespaces = ["foglio", "monitoring"]
  }
}
