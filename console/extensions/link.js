(() => {
  const link = document.createElement("a");
  link.href = "/product/";
  link.textContent = "배포 설정";
  link.setAttribute("aria-label", "배포 설정 · AI Provider와 증적 가져오기");
  Object.assign(link.style, {position:"fixed",right:"16px",bottom:"6px",zIndex:"50",font:"12px system-ui",
    background:"Canvas",color:"CanvasText",padding:"3px 8px",border:"1px solid GrayText",borderRadius:"5px"});
  document.body.append(link);
})();
