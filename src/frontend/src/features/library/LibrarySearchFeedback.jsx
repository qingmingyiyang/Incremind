export function LibrarySearchFeedback({ id, project, scene, layer, query, loading, error, empty, onSearchSources }) {
  // 范围说明只在输入了搜索词时显示；静止时隐藏但仍作为搜索框的 aria-describedby
  return <>
    <p id={id} className="library-search-scope" hidden={!query}>搜索范围 · <span data-user-content="">{project}</span> / {scene ? <span data-user-content="">{scene}</span> : '全部场景'} / {layer}</p>
    {!error && (loading ? <p className="library-search-feedback" role="status">{query ? '搜索中' : '读取中'}</p> : empty &&
      <div className="library-search-feedback">
        <span role="status">{query ? `这个范围没有匹配的${layer}` : `暂无${layer}`}</span>
        {query && onSearchSources && <button type="button" onClick={onSearchSources}>搜原件</button>}
      </div>)}
  </>;
}

export function LibraryMatch({ match }) {
  if (!match?.quote) return null;
  return <span className="library-search-match">{match.pre}<mark>{match.quote}</mark>{match.post}</span>;
}
