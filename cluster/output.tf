output "aws_vpc_id" {
  value = aws_vpc.main.id
}
output "public_subnet_id" {
  value = aws_subnet.public.id
}

output "ecs_cluster_id" {
  value = aws_ecs_cluster.iot_cluster.id
}

output "efs_id" {
  value = aws_efs_file_system.greengrassCoreFS.id
}
