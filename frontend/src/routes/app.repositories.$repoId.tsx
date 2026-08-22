import { createFileRoute } from "@tanstack/react-router"
import { RepoDetailPage } from "@/features/repositories/repo-detail-page"

export const Route = createFileRoute("/app/repositories/$repoId")({
  component: RouteComponent,
})

function RouteComponent() {
  const { repoId } = Route.useParams()
  return <RepoDetailPage repoId={repoId} />
}
