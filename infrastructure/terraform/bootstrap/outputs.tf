output "state_bucket_name" {
  description = "demo backend의 terraform init -backend-config=\"bucket=...\" 값"
  value       = aws_s3_bucket.tfstate.bucket
}

output "state_bucket_arn" {
  description = "State 버킷 ARN"
  value       = aws_s3_bucket.tfstate.arn
}
