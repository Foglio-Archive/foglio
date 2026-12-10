async (page) => {
 await page.unroute("**/api/**");
 const checks = [];
 const check = (ok, name) => { if (!ok) throw new Error(name); checks.push(name); };
 const movie = {id:900001,title:"실제 API 검증 작품",original_title:"API Movie",release_date:null,release_year:null,poster_url:null,backdrop_url:null,genre_ids:[878],rating:null,vote_count:0,popularity:1,watched:false,bookmarked:false,personal_rating:null};
 const list = (over={}) => ({items:[movie],page:1,page_size:20,total:null,total_pages:null,has_next:false,truncated:true,...over});
 let mode = "search", failed = true, requests = [];
 await page.route("**/api/**", async route => {
  const url = new URL(route.request().url()); requests.push(url.pathname+url.search);
  let data, status=200;
  if(url.pathname==="/api/catalog/genres") data=[{id:878,name:"SF"}];
  else if(url.pathname==="/api/catalog/providers") data=[{code:"netflix",name:"넷플릭스",tmdb_provider_ids:[8],logo_url:null,available_for_filter:true},{code:"coupang_play",name:"쿠팡플레이",tmdb_provider_ids:[337],logo_url:null,available_for_filter:false},{code:"wavve",name:"웨이브",tmdb_provider_ids:[356],logo_url:null,available_for_filter:true}];
  else if(url.pathname==="/api/me/settings") data={provider_codes:mode==="no_subs"?["coupang_play"]:["netflix","coupang_play"],genre_ids:[878],onboarding_completed:true};
  else if(url.pathname==="/api/movies") {
   if(mode==="slow") await new Promise(resolve => setTimeout(resolve, 5200));
   if(mode==="error"&&failed) {status=503;data={error:{code:"UPSTREAM_UNAVAILABLE"}};}
   else if(mode==="bad" || mode==="invalid") {status=mode==="bad"?400:422;data={error:{code:"INVALID_QUERY"}};}
   else if(mode==="empty") data=list({items:[],total:0,total_pages:0,truncated:false});
   else data=list({page:Number(url.searchParams.get("page")||1),has_next:url.searchParams.get("page")!=="2"});
  } else if(url.pathname.startsWith("/api/home/sections/")) {
    const section=url.pathname.split("/").pop();
    if(section==="now_playing"&&failed) {status=502;data={error:{code:"UPSTREAM_UNAVAILABLE"}};}
    else if(section==="taste") data={...list({items:[],truncated:false}),section,state:"no_preferences"};
    else if(section==="my_ott") data={...list({items:[],truncated:false}),section,state:"no_subscriptions"};
    else data={...list({items:[{...movie,rank:null,reason:null,kr_release_date:section==="upcoming"?"2026-12-10":null,related_artists:null}]}),section,state:"normal"};
  } else if(url.pathname.endsWith("/similar")) {status=503;data={error:{code:"UPSTREAM_UNAVAILABLE"}};}
  else if(url.pathname==="/api/movies/900001") data={...movie,overview:"검증용 줄거리",runtime_minutes:null,genres:[{id:878,name:"SF"}],kr_release_date:null,certification:null,directors:[{id:42,name:"실제 감독",original_name:null,profile_url:null,roles:["director"]}],cast:[],providers:mode==="providers"?[{provider_id:1,code:"netflix",name:"넷플릭스",logo_url:null,types:["flatrate"],subscribed:true},{provider_id:2,code:null,name:"대여서비스",logo_url:null,types:["rent","buy"],subscribed:false},{provider_id:3,code:null,name:"무료서비스",logo_url:null,types:["free"],subscribed:false},{provider_id:4,code:null,name:"광고서비스",logo_url:null,types:["ads"],subscribed:false}]:[],providers_status:mode==="providers"?"available":"unavailable",trailer:null,trailer_status:"empty",release_status:"empty"};
  else if(url.pathname==="/api/people/42") data={id:42,name:"실제 감독",original_name:null,profile_url:null,roles:["director"],birthday:null,birthplace:null,biography:"필모그래피 소개",favorite:false,available_roles:["director"]};
  else if(url.pathname==="/api/people/42/movies") data=list({items:[{movie,roles:["director"],characters:[],jobs:[]}]});
  else {data={};status=404;}
  await route.fulfill({status,contentType:"application/json",body:JSON.stringify(data)});
 });
 await page.goto("http://localhost:3000/search");
 await page.getByText("실제 API 검증 작품",{exact:true}).first().waitFor();
 check(await page.getByText(/조회 범위 제한/).isVisible(),"nullable totals and truncated notice");
 check(!(await page.locator("body").innerText()).includes("null편"),"no fabricated null total");
 await page.getByRole("button",{name:"다음",exact:true}).click();
 await page.waitForURL("**page=2");
 await page.getByText("실제 API 검증 작품",{exact:true}).first().waitFor();
 check(await page.getByRole("button",{name:"다음",exact:true}).isDisabled(),"has_next=false stops unknown-total paging");
 await page.getByRole("button",{name:"내 OTT",exact:true}).click();
 await page.getByRole("button",{name:"OTT",exact:true}).click();
 check(await page.getByText("넷플릭스",{exact:true}).isVisible() && await page.getByText("쿠팡플레이",{exact:true}).count()===0 && await page.getByText("웨이브",{exact:true}).count()===0,"only subscribed filterable OTT offered");
 mode="empty";await page.goto("http://localhost:3000/search");
 await page.getByText("검색 결과 0편",{exact:true}).waitFor();
 check(await page.getByText(/조건에 맞는 영화가 없어요/).isVisible(),"200 empty differs from error");
 mode="error";await page.reload();
 await page.getByText(/영화 목록을 불러오지 못했어요/).waitFor();
 failed=false;await page.getByRole("button",{name:"다시 시도"}).click();
 await page.getByText("실제 API 검증 작품",{exact:true}).first().waitFor();
 check(true,"503 error and successful retry");
 mode="bad";await page.reload();await page.getByText(/영화 목록을 불러오지 못했어요/).waitFor();
 check(await page.getByRole("button",{name:"다시 시도"}).isVisible(),"400 bad query remains error with retry");
 mode="no_subs";await page.goto("http://localhost:3000/search?scope=my_ott");
 await page.getByRole("link",{name:"구독 OTT 설정하기"}).waitFor();
 check(true,"non-filterable-only subscription prompts registration");
 mode="home";failed=true;requests=[];await page.goto("http://localhost:3000/");
 await page.locator("#now-playing").getByRole("button",{name:"다시 시도"}).waitFor();
 check(await page.locator("#popular").getByText("실제 API 검증 작품",{exact:true}).first().count()>0,"one home section failure preserves popular");
 check(await page.locator("#taste").getByRole("link",{name:"개인 설정하기"}).isVisible(),"preference registration state");
 check(await page.locator("#my-ott").getByRole("link",{name:"개인 설정하기"}).isVisible(),"subscription registration state");
 failed=false;await page.locator("#now-playing").getByRole("button",{name:"다시 시도"}).click();
 await page.locator("#now-playing").getByText("실제 API 검증 작품",{exact:true}).first().waitFor();
 const homeRequest=requests.find(x=>x.startsWith("/api/home/sections/now_playing?"));
 await page.locator("#now-playing").getByRole("link",{name:/더보기/}).click();
 await page.getByText("실제 API 검증 작품",{exact:true}).first().waitFor();
 check(requests.filter(x=>x===homeRequest).length>=2,"home and more use identical endpoint and parameters");
 mode="detail";await page.goto("http://localhost:3000/movies/900001");
 await page.getByText("검증용 줄거리",{exact:true}).waitFor();
 await page.getByText("비슷한 영화를 불러오지 못했어요.",{exact:true}).waitFor();
 check(await page.getByText("시청 가능한 OTT 정보를 확인할 수 없어요.",{exact:true}).isVisible(),"provider unavailable differs from empty");
 check(await page.getByText("검증용 줄거리",{exact:true}).isVisible(),"similar 503 does not hide detail");
 mode="providers";await page.reload();
 await page.getByText(/넷플릭스 \(내 구독\)/).waitFor();
 check(await page.getByText(/대여서비스.*대여, 구매/).isVisible(),"all offer types and subscribed label");
 await page.getByRole("button",{name:"OTT 더보기 (+1)",exact:true}).click();
 check(await page.getByText(/광고서비스.*광고 포함/).isVisible(),"more than three providers expands with text fallback");
 await page.getByRole("link",{name:"실제 감독",exact:true}).click();
 await page.getByText("필모그래피 소개",{exact:true}).waitFor();
 check(await page.getByText("실제 API 검증 작품",{exact:true}).first().isVisible(),"real person link and filmography");
 mode="invalid";await page.goto("http://localhost:3000/search");await page.getByText(/영화 목록을 불러오지 못했어요/).waitFor();
 check(await page.getByRole("button",{name:"다시 시도"}).isVisible(),"422 remains error with retry");
 mode="slow";await page.reload();
 await page.getByRole("status",{name:"영화 목록 불러오는 중"}).waitFor();
 check(true,"loading remains visible for slow first request");
 await page.getByText("실제 API 검증 작품",{exact:true}).first().waitFor({timeout:10000});
 check(true,"five-second request resolves to results");
 mode="search";requests=[];await page.goto("http://localhost:3000/discover/genres/878");
 await page.getByText("실제 API 검증 작품",{exact:true}).first().waitFor();
 check(requests.some(x=>x.startsWith("/api/movies?") && x.includes("genre_ids=878")),"genre page uses movies API genre filter");
 requests=[];await page.goto("http://localhost:3000/discover/curation/space");
 await page.getByText("실제 API 검증 작품",{exact:true}).first().waitFor();
 check(requests.some(x=>x==="/api/home/sections/curation?page=1&page_size=20&theme_id=space"),"curation uses home section contract");
 await page.addInitScript(() => { Date.now = () => Date.parse("2026-12-09T15:30:00Z"); });
 mode="home";failed=false;await page.goto("http://localhost:3000/");
 await page.locator("#upcoming").getByText("2026.12.10 | D-DAY",{exact:true}).waitFor();
 check(true,"D-day compares KST calendar dates across UTC midnight");
 return {passed:checks.length,checks};
}
