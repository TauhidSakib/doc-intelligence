// One stroke icon set for the whole app: 24px grid, 1.5px stroke, round caps. Drawn for this project.
type P = { size?: number; className?: string };
const base = (size = 16) => ({ width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.5, strokeLinecap: "round" as const, strokeLinejoin: "round" as const });

export const IconUpload = ({ size }: P) => <svg {...base(size)}><path d="M12 16V4M7 9l5-5 5 5" /><path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" /></svg>;
export const IconDocs = ({ size }: P) => <svg {...base(size)}><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5M9 13h6M9 17h4" /></svg>;
export const IconReview = ({ size }: P) => <svg {...base(size)}><path d="M9 11l2 2 4-4" /><path d="M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0z" /></svg>;
export const IconSearch = ({ size }: P) => <svg {...base(size)}><circle cx="11" cy="11" r="6.5" /><path d="M20 20l-4-4" /></svg>;
export const IconCompare = ({ size }: P) => <svg {...base(size)}><path d="M7 4v16M17 4v16M3 8l4-4 4 4M13 16l4 4 4-4" /></svg>;
export const IconInvoice = ({ size }: P) => <svg {...base(size)}><path d="M6 3h12v18l-3-2-3 2-3-2-3 2z" /><path d="M9 8h6M9 12h6M9 16h3" /></svg>;
export const IconAlert = ({ size }: P) => <svg {...base(size)}><path d="M12 9v4M12 17h.01" /><path d="M10.3 3.9L2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" /></svg>;
export const IconRefresh = ({ size }: P) => <svg {...base(size)}><path d="M20 11a8 8 0 0 0-14.9-3M4 4v4h4M4 13a8 8 0 0 0 14.9 3M20 20v-4h-4" /></svg>;
export const IconDownload = ({ size }: P) => <svg {...base(size)}><path d="M12 4v12M7 11l5 5 5-5M4 20h16" /></svg>;
export const IconTrash = ({ size }: P) => <svg {...base(size)}><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></svg>;
export const IconBack = ({ size }: P) => <svg {...base(size)}><path d="M19 12H5M11 6l-6 6 6 6" /></svg>;
export const IconCheck = ({ size }: P) => <svg {...base(size)}><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>;
export const IconClock = ({ size }: P) => <svg {...base(size)}><circle cx="12" cy="12" r="8" /><path d="M12 8v4l3 2" /></svg>;
export const IconPlus = ({ size }: P) => <svg {...base(size)}><path d="M12 5v14M5 12h14" /></svg>;
export const IconX = ({ size }: P) => <svg {...base(size)}><path d="M6 6l12 12M18 6L6 18" /></svg>;
export const IconMark = ({ size }: P) => <svg {...base(size)}><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4" /><path d="M9 12.5l2 2 4-4" /></svg>;
export const IconSort = ({ size, dir }: P & { dir?: "ascending" | "descending" }) => <svg {...base(size)}>{dir === "ascending" ? <path d="M8 14l4-4 4 4" /> : dir === "descending" ? <path d="M8 10l4 4 4-4" /> : <path d="M8 10l4-4 4 4M8 14l4 4 4-4" />}</svg>;
