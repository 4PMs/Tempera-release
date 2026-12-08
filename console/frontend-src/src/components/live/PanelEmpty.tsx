/** The one empty state for the Run side panels: a centered, muted sentence with the same inset and height in every tab. */
export const PanelEmpty = ({ children }: { children: React.ReactNode }) => (
  <p className="m-0 px-4 py-10 text-center text-sm text-muted-foreground">{children}</p>
);
