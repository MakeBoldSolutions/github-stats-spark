import useMaintenanceFile from "@/hooks/useMaintenanceFile";
import { isAssurancePayload } from "@/utils/assurance";

/** The worker's functional assurance assessment, or null. */
export default function useAssurance() {
  return useMaintenanceFile("assurance.json", isAssurancePayload);
}
