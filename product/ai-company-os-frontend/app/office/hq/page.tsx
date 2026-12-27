import Headquarters from '../../../features/office/hq/Headquarters';

type OfficeHqPageProps = {
  searchParams?: Promise<{view?: string | string[]}>;
};

export default async function OfficeHqPage({searchParams}: OfficeHqPageProps) {
  const params = searchParams ? await searchParams : undefined;
  const view = Array.isArray(params?.view) ? params.view[0] : params?.view;
  const company = view === 'company';
  return <Headquarters key={company ? 'company' : 'sample'} company={company} />;
}
