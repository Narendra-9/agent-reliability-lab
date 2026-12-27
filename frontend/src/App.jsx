import { useEffect, useState } from 'react';
import Chat from './Chat.jsx';
import Results from './Results.jsx';

// The page is in the address, after the #, so links and the back button work.
function useRoute() {
  const read = () => window.location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent);
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const update = () => setRoute(read());
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  return route;
}

export default function App() {
  const [page, ...path] = useRoute();
  const onResults = page === 'results';
  return (
    <>
      <header>
        <svg className="logo" viewBox="0 0 44 44" aria-hidden="true">
          <circle cx="22" cy="22" r="22" fill="#2b1230" />
          <path d="M10 23h24a12 12 0 0 1-24 0Z" fill="#fff" />
          <path d="M12.5 20.5a9.5 8 0 0 1 19 0Z" fill="#ffc21a" />
        </svg>
        <h1>QuickBite support</h1>
        <nav className="tabs" aria-label="Pages">
          <a href="#/" aria-current={onResults ? undefined : 'page'}>Chat</a>
          <a href="#/results" aria-current={onResults ? 'page' : undefined}>Results</a>
        </nav>
      </header>
      {/* The chat stays alive while someone looks at the results. */}
      <Chat hidden={onResults} />
      {onResults && <Results path={path} />}
    </>
  );
}
