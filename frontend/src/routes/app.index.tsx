import { createFileRoute } from "@tanstack/react-router"
import { DashboardPage } from "@/features/repositories/repositories-page"

export const Route = createFileRoute("/app/")({
  component: DashboardPage,
})
