// A font written into the page as a data: address (app/inlineFonts.ts).
declare module '*.woff2?inline' {
  const address: string
  export default address
}
