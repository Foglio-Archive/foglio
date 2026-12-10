# B(FGL-13) ECR 저장소 4개. 이미지 push는 기반 인프라 Apply 이후 각 담당자가 한다.
# - A push 권한: 기존 IAM 그룹 정책 FoglioECRPushPolicy(foglio-frontend, foglio-game)를 재사용한다.
# - 노드 pull 권한: foglio-eks-node-role의 AmazonEC2ContainerRegistryPullOnly.

locals {
  ecr_repositories = toset(["foglio-frontend", "foglio-web", "foglio-ai", "foglio-game"])
}

resource "aws_ecr_repository" "app" {
  for_each = local.ecr_repositories

  name                 = each.key
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false # 이미지가 남아 있으면 destroy가 실패한다(삭제는 별도 승인)

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

# 롤백 대상 보호: 태그가 있는 이미지(커밋 SHA, v2/v3)는 만료시키지 않는다.
# 태그 없는 이미지(덮어쓰기·실패한 push 잔여물)만 14일 뒤 정리한다.
resource "aws_ecr_lifecycle_policy" "app" {
  for_each = aws_ecr_repository.app

  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Expire untagged images after 14 days; tagged images are kept for rollback"
      selection = {
        tagStatus   = "untagged"
        countType   = "sinceImagePushed"
        countUnit   = "days"
        countNumber = 14
      }
      action = { type = "expire" }
    }]
  })
}
