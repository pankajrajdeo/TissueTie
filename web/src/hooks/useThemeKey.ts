import { useEffect, useState } from 'react';

export const useThemeKey = () => {
  const read = () =>
    `${document.documentElement.dataset.theme}|${document.documentElement.dataset.density}`;
  const [key, setKey] = useState(read);
  useEffect(() => {
    const observer = new MutationObserver(() => setKey(read()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme', 'data-density']
    });
    return () => observer.disconnect();
  }, []);
  return key;
};
