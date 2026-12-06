import useMaintenanceFile from "@/hooks/useMaintenanceFile";
import { isPullRequestPayload } from "@/utils/pullRequests";

/** The worker's pull request and CI evidence, or null. */
export default function usePullRequests() {
  return useMaintenanceFile("pull-requests.json", isPullRequestPayload);
}
