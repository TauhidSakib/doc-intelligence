import { readFileSync } from "fs";
import path from "path";
import DocumentView from "./DocumentView";

// The static demo build pre-renders one page per saved document; the normal build renders on request.
export function generateStaticParams() {
  if (process.env.NEXT_PUBLIC_DEMO !== "1") return [];
  const docs: { id: string }[] = JSON.parse(readFileSync(path.join(process.cwd(), "public/demo/documents.json"), "utf8"));
  return docs.map((d) => ({ id: d.id }));
}

export default async function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <DocumentView id={id} />;
}
