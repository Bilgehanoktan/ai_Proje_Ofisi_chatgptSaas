import Dashboard from '../../features/Dashboard';
import {parseOfficePreviewMode} from '../../features/office/atrium3d/previewMode';

type OfficePageProps = {
  searchParams?: Promise<{preview?: string | string[]}>;
};

export default async function Page({searchParams}: OfficePageProps) {
  const params = searchParams ? await searchParams : undefined;
  const previewMode = parseOfficePreviewMode(params?.preview);
  return (
    <Dashboard
      key={`office-fullscreen:${previewMode ?? 'live'}`}
      initialView="office"
      previewMode={previewMode}
    />
  );
}
