import MultiFloorOfficeCenter from '../../features/office/MultiFloorOfficeCenter';
import Headquarters from '../../features/office/hq/Headquarters';
import Dashboard from '../../features/Dashboard';
import {parseOfficePreviewMode} from '../../features/office/atrium3d/previewMode';

type OfficePageProps = {
  searchParams?: Promise<{view?: string | string[]; preview?: string | string[]}>;
};

export default async function Page({searchParams}: OfficePageProps) {
  const params = searchParams ? await searchParams : undefined;
  const previewMode = parseOfficePreviewMode(params?.preview);
  if (previewMode === 'atelier') return <MultiFloorOfficeCenter previewMode={previewMode} />;
  if (previewMode === 'atrium3d' || (previewMode === null && params?.view !== 'floors')) {
    const company = !previewMode && params?.view === 'company';
    return <Headquarters key={company ? 'company' : 'sample'} company={company} />;
  }
  return (
    <Dashboard
      key={`office-fullscreen:${previewMode ?? 'live'}`}
      initialView="office"
      previewMode={previewMode}
    />
  );
}
