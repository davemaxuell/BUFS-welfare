import PermissionGrant from '@/components/ui/permission-grant';

export default function Demo() {
  return (
    <PermissionGrant
      capability="repository write access"
      className="w-full max-w-lg"
      description="The coding agent needs permission to edit the files required for this task."
      duration="Until this task ends"
      restrictions={['Access anything outside this repository']}
      scope={[
        <>
          Read and edit files in <code>src/components</code>
        </>,
        <>
          Run <code>pnpm</code> validation commands
        </>,
      ]}
    />
  );
}
