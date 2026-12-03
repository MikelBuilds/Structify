const paths = {
 dashboard: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 file: 'M6 3h8l5 5v13H6z M14 3v6h5 M9 13h7 M9 16h5',
 batches: 'M3 7l9-5 9 5-9 5z M3 12l9 5 9-5 M3 17l9 5 9-5',
 upload: 'M12 15V3 M7 8l5-5 5 5 M4 15v5h16v-5',
 spending: 'M3 3v17h18 M7 15V9 M12 15V5 M17 15v-4',
 chat: 'M3 4h18v12H9l-6 5z M7 9h10',
 history: 'M4 8a9 9 0 1 1-1 7 M3 3v6h6 M12 7v6l4 2',
 panel: 'M3 4h18v16H3z M9 4v16', check:'m5 12 4 4 10-10',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v6h4',
 alert:'m12 3 10 17H2z M12 9v5 M12 16v1'
};
export default function Icon({name,size=18}) {
 return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinejoin="round" strokeLinecap="round"><path d={paths[name]} /></svg>;
}
