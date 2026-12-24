// The width at which the pages go to one column (the same 640px as in the styles).
export const isPhone = () => typeof window !== 'undefined' && !!window.matchMedia?.('(max-width: 640px)')?.matches
