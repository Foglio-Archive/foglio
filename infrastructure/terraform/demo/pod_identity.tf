# B(FGL-13) Pod Identity association. Auto Mode에 Pod Identity Agent가 내장돼 있어 애드온을 따로 설치하지 않는다.
# ServiceAccount 자체는 Argo CD manifest가 만든다. Frontend/Game에는 AWS 권한을 주지 않는다.
# disable_session_tags는 기본값(false)을 유지한다. Role Trust Policy가 세션 태그를 조건으로 쓴다.

resource "aws_eks_pod_identity_association" "ai" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = local.k8s_namespace
  service_account = "foglio-ai"
  role_arn        = aws_iam_role.ai_pod.arn
}

resource "aws_eks_pod_identity_association" "web" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = local.k8s_namespace
  service_account = "foglio-web"
  role_arn        = aws_iam_role.web_pod.arn
}
