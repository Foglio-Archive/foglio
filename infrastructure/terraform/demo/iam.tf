# B(FGL-13) IAM: EKS Auto Mode 클러스터/노드 Role, AI/Web Pod Identity Role.
# Pod Identity association(Role <-> ServiceAccount 연결)은 eks.tf에서 만든다.
# 정책 이름과 Trust Policy는 AWS 문서(EKS Auto Mode cluster/node role, Pod Identity,
# Bedrock global cross-Region inference, SES access control) 기준이다.

locals {
  k8s_namespace = "foglio"
  # Trust 조건용. 클러스터 리소스를 참조하면 Role -> 클러스터 순서가 꼬이므로 이름으로 조립한다.
  eks_cluster_arn = "arn:aws:eks:${var.aws_region}:${var.aws_account_id}:cluster/${var.cluster_name}"

  bedrock_profile_id = "global.amazon.nova-2-lite-v1:0"
  bedrock_model_id   = "amazon.nova-2-lite-v1:0"
  # get-inference-profile 결과의 대상 모델 2개(리전 모델, 리전 없는 글로벌 모델)와 같다.
  bedrock_profile_arn        = "arn:aws:bedrock:${var.aws_region}:${var.aws_account_id}:inference-profile/${local.bedrock_profile_id}"
  bedrock_regional_model_arn = "arn:aws:bedrock:${var.aws_region}::foundation-model/${local.bedrock_model_id}"
  bedrock_global_model_arn   = "arn:aws:bedrock:::foundation-model/${local.bedrock_model_id}"

  bedrock_invoke_actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]

  # SES 발신 주소가 정해지기 전에는 Web Role만 만들고 SES 권한은 붙이지 않는다.
  web_ses_enabled = length(var.ses_identity_arns) > 0
}

# ---------------------------------------------------------------------------
# EKS Auto Mode 클러스터 Role
# ---------------------------------------------------------------------------
data "aws_iam_policy_document" "eks_cluster_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole", "sts:TagSession"]

    principals {
      type        = "Service"
      identifiers = ["eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "eks_cluster" {
  name               = "${var.project}-eks-cluster-role"
  assume_role_policy = data.aws_iam_policy_document.eks_cluster_trust.json
}

resource "aws_iam_role_policy_attachment" "eks_cluster" {
  for_each = toset([
    "AmazonEKSClusterPolicy",
    "AmazonEKSComputePolicy",
    "AmazonEKSBlockStoragePolicyV2",
    "AmazonEKSLoadBalancingPolicy",
    "AmazonEKSNetworkingPolicy",
  ])

  role       = aws_iam_role.eks_cluster.name
  policy_arn = "arn:aws:iam::aws:policy/${each.key}"
}

# ---------------------------------------------------------------------------
# EKS Auto Mode 노드 Role. 앱 권한(Bedrock, SES)은 노드가 아니라 Pod Identity로만 준다.
# ---------------------------------------------------------------------------
data "aws_iam_policy_document" "eks_node_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "eks_node" {
  name               = "${var.project}-eks-node-role"
  assume_role_policy = data.aws_iam_policy_document.eks_node_trust.json
}

resource "aws_iam_role_policy_attachment" "eks_node" {
  for_each = toset([
    "AmazonEKSWorkerNodeMinimalPolicy",
    "AmazonEC2ContainerRegistryPullOnly",
  ])

  role       = aws_iam_role.eks_node.name
  policy_arn = "arn:aws:iam::aws:policy/${each.key}"
}

# ---------------------------------------------------------------------------
# Pod Identity Trust: pods.eks.amazonaws.com가 foglio-eks 클러스터의 지정
# namespace/ServiceAccount 세션으로만 맡는다. 조건은 Pod Identity 세션 태그를 쓰므로
# association의 disable_session_tags는 false(기본)로 둬야 한다.
# ---------------------------------------------------------------------------
data "aws_iam_policy_document" "pod_trust" {
  for_each = toset(["foglio-ai", "foglio-web"])

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole", "sts:TagSession"]

    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/eks-cluster-arn"
      values   = [local.eks_cluster_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/kubernetes-namespace"
      values   = [local.k8s_namespace]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/kubernetes-service-account"
      values   = [each.key]
    }
  }
}

# ---------------------------------------------------------------------------
# AI Pod Role: Bedrock global.amazon.nova-2-lite-v1:0 호출만 허용
# ---------------------------------------------------------------------------
resource "aws_iam_role" "ai_pod" {
  name               = "${var.project}-ai-pod-role"
  assume_role_policy = data.aws_iam_policy_document.pod_trust["foglio-ai"].json
}

# 글로벌 추론 프로필은 세 문이 모두 있어야 호출된다(프로필, 요청 리전 모델, 리전 없는 글로벌 모델).
data "aws_iam_policy_document" "ai_bedrock" {
  statement {
    sid       = "GlobalProfile"
    effect    = "Allow"
    actions   = local.bedrock_invoke_actions
    resources = [local.bedrock_profile_arn]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = [var.aws_region]
    }
  }

  statement {
    sid       = "RegionalModelViaProfile"
    effect    = "Allow"
    actions   = local.bedrock_invoke_actions
    resources = [local.bedrock_regional_model_arn]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = [var.aws_region]
    }

    condition {
      test     = "StringEquals"
      variable = "bedrock:InferenceProfileArn"
      values   = [local.bedrock_profile_arn]
    }
  }

  statement {
    sid       = "GlobalModelViaProfile"
    effect    = "Allow"
    actions   = local.bedrock_invoke_actions
    resources = [local.bedrock_global_model_arn]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = ["unspecified"]
    }

    condition {
      test     = "StringEquals"
      variable = "bedrock:InferenceProfileArn"
      values   = [local.bedrock_profile_arn]
    }
  }
}

resource "aws_iam_role_policy" "ai_bedrock" {
  name   = "bedrock-nova-2-lite-invoke"
  role   = aws_iam_role.ai_pod.id
  policy = data.aws_iam_policy_document.ai_bedrock.json
}

# ---------------------------------------------------------------------------
# Web Pod Role: OTP 메일 발송(sesv2 SendEmail)만 허용. SES 신원이 정해지면 권한이 붙는다.
# ---------------------------------------------------------------------------
resource "aws_iam_role" "web_pod" {
  name               = "${var.project}-web-pod-role"
  assume_role_policy = data.aws_iam_policy_document.pod_trust["foglio-web"].json
}

data "aws_iam_policy_document" "web_ses" {
  count = local.web_ses_enabled ? 1 : 0

  # sandbox에서는 발신 identity와 함께 수신 identity도 권한 검사 대상이다. 발신 주소는 아래 조건으로 고정한다.
  statement {
    sid       = "SendOtpMail"
    effect    = "Allow"
    actions   = ["ses:SendEmail"]
    resources = concat(var.ses_identity_arns, var.ses_sandbox_recipient_arns)

    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [var.ses_from_address]
    }
  }
}

resource "aws_iam_role_policy" "web_ses" {
  count = local.web_ses_enabled ? 1 : 0

  name   = "ses-send-otp"
  role   = aws_iam_role.web_pod.id
  policy = data.aws_iam_policy_document.web_ses[0].json
}
