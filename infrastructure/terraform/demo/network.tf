# VPC 네트워크: 2 AZ, AZ마다 public/private subnet 1개, IGW 1개, 단일 NAT Gateway.
# 단일 NAT는 과제 비용 절감을 위한 의도적 선택이다 (AZ A 장애 시 private 아웃바운드 중단 감수).

# 계정에서 실제 사용 가능한 AZ를 조회한다. availability_zones 변수를 주면 그 값을 우선한다.
data "aws_availability_zones" "available" {
  state = "available"

  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

locals {
  name = "${var.project}-${var.environment}"

  azs = length(var.availability_zones) == 2 ? var.availability_zones : slice(data.aws_availability_zones.available.names, 0, 2)

  # EKS가 서브넷을 이 클러스터용으로 인식하게 하는 공통 태그
  cluster_tag = { "kubernetes.io/cluster/${var.cluster_name}" = "shared" }
}

resource "aws_vpc" "main" {
  cidr_block = var.vpc_cidr

  # EKS, ALB, Pod Identity 등이 VPC 내부 DNS를 쓰므로 둘 다 켠다.
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = "${var.project}-vpc" }
}

# 기본 보안그룹은 규칙을 모두 비워 실수로 쓰이지 않게 잠근다.
resource "aws_default_security_group" "default" {
  vpc_id = aws_vpc.main.id

  tags = { Name = "${local.name}-default-sg-locked" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = { Name = "${local.name}-igw" }
}

# public subnet: 인터넷 공개 ALB와 NAT Gateway가 놓인다. 노드는 두지 않으므로 공인 IP 자동 할당은 끈다.
resource "aws_subnet" "public" {
  count = 2

  vpc_id                  = aws_vpc.main.id
  cidr_block              = var.public_subnet_cidrs[count.index]
  availability_zone       = local.azs[count.index]
  map_public_ip_on_launch = false

  tags = merge(local.cluster_tag, {
    Name                     = "${local.name}-public-${local.azs[count.index]}"
    Tier                     = "public"
    "kubernetes.io/role/elb" = "1"
  })
}

# private subnet: EKS Auto Mode 노드와 Pod가 놓인다. 내부 LB가 필요할 때를 위해 internal-elb 태그를 둔다.
resource "aws_subnet" "private" {
  count = 2

  vpc_id            = aws_vpc.main.id
  cidr_block        = var.private_subnet_cidrs[count.index]
  availability_zone = local.azs[count.index]

  tags = merge(local.cluster_tag, {
    Name                              = "${local.name}-private-${local.azs[count.index]}"
    Tier                              = "private"
    "kubernetes.io/role/internal-elb" = "1"
  })
}

# NAT Gateway용 고정 공인 IP. 공인 IPv4는 시간당 과금된다.
resource "aws_eip" "nat" {
  domain = "vpc"

  tags = { Name = "${local.name}-nat-eip" }

  depends_on = [aws_internet_gateway.main]
}

# 단일 NAT Gateway를 첫 번째 AZ(AZ A)의 public subnet에 둔다.
resource "aws_nat_gateway" "main" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[0].id

  tags = { Name = "${local.name}-nat-${local.azs[0]}" }

  depends_on = [aws_internet_gateway.main]
}

# public 라우팅: 0.0.0.0/0 -> IGW
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = { Name = "${local.name}-public-rt" }
}

resource "aws_route_table_association" "public" {
  count = 2

  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# private 라우팅: 두 AZ 모두 0.0.0.0/0 -> 단일 NAT. NAT가 하나라 라우팅 테이블도 하나로 공유한다.
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main.id
  }

  tags = { Name = "${local.name}-private-rt" }
}

resource "aws_route_table_association" "private" {
  count = 2

  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}
