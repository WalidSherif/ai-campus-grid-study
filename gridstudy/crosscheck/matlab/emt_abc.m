function r = emt_abc(mode, scr, xr, pll, o)
% Three-phase (abc) time-domain model of the battery plant. Network solved per phase with the trapezoidal rule; the control
% is a sampled digital controller (100 us) whose output acts one sample later, as on real hardware. Optional two-level PWM bridge.
% Optional o.freeze (grid-forming): 1 holds the droop angle while the current is limited or the voltage is low; 2 also clamps the current reference.
% Same ratings, filter and gains as gridstudy/converter/emt.py, written separately as a check on it. mode: 0 grid-following, 1 grid-forming.
WB = 2*pi*60; LF=.15; RF=.005; CF=.05; RD=.15; IMAX=1.2; VCMAX=1.3; Ts=100e-6; RV=.1; LV=.3; droop=.01;
n = max([numel(mode) numel(scr) numel(xr) numel(pll)]); f = @(a) reshape(a,1,[]).*ones(1,n);
mode=f(mode)>0.5; scr=f(scr); xr=f(xr); pll=f(pll); Rg=1./scr./sqrt(1+xr.^2); Lg=Rg.*xr;
if ~isfield(o,'freeze'), o.freeze=0; end
dt=o.dt; ns=round(Ts/dt); N=round(o.tend/dt); a=exp(2j*pi/3);
Ad=zeros(3,3,n); Bd=zeros(3,2,n);
for k=1:n
    A=WB*[-(RF+RD)/LF, -1/LF, RD/LF; 1/CF, 0, -1/CF; RD/Lg(k), 1/Lg(k), -(RD+Rg(k))/Lg(k)]; B=WB*[1/LF 0; 0 0; 0 -1/Lg(k)];
    M=eye(3)-dt/2*A; Ad(:,:,k)=M\(eye(3)+dt/2*A); Bd(:,:,k)=M\(dt*B);
end
g=@(i,j) reshape(Ad(i,j,:),1,[]); b=@(i,j) reshape(Bd(i,j,:),1,[]);
A11=g(1,1);A12=g(1,2);A13=g(1,3);A21=g(2,1);A22=g(2,2);A23=g(2,3);A31=g(3,1);A32=g(3,2);A33=g(3,3);
B11=b(1,1);B12=b(1,2);B21=b(2,1);B22=b(2,2);B31=b(3,1);B32=b(3,2);
ph=[0;-2*pi/3;2*pi/3]; ic=zeros(3,n); ig=ic; vc=cos(ph)*ones(1,n);
th=zeros(1,n); xw=th; xi=th+0j; xp=th; xv=th; pf=th; qf=th+~mode; vf=th+1; iv=th+0j; un=vc; ur=vc; u=vc; carr=0;
wn=2*pi*pll; kpp=2*.7*wn/WB; kip=wn.^2/WB; wc=2*pi*300; kpc=wc*LF/WB; kic=wc*RF/WB*20;
fb=2*pi*(5*mode+30*~mode); m=floor(N/ns)+1; [V,I,P,W]=deal(nan(m,n)); T=(0:m-1)'*Ts; j=0; Ipk=zeros(m,n);
cl=@(z,m0) z.*min(1,m0./max(abs(z),1e-9)); sv=@(x) 2/3*(x(1,:)+a*x(2,:)+conj(a)*x(3,:)); pk=zeros(1,n);
for k=0:N-1
    t=k*dt; e=o.src(t,ph); e=e-mean(e); 
    if mod(k,ns)==0
        j=j+1; va=sv(vc+RD*(ic-ig)); ia=sv(ic); r0=exp(-1j*(WB*t+th)); vd=va.*r0; id=ia.*r0; S=va.*conj(ia); vm=abs(va);
        pref=o.p0*min(1,t/0.4); ep=pref-pf; 
        ev=1-(mode.*vm+~mode.*qf); dpll=kpp.*imag(vd)+xw; dg=droop*ep;
        ifl=(0.3*ep+xp)-1j*(2*ev+xv); q=max(-IMAX,min(IMAX,imag(ifl))); dm=sqrt(max(IMAX^2-q.^2,0)); is=max(-dm,min(dm,real(ifl)))+1j*q;
        ref=is; ref(mode)=cl(iv(mode),IMAX); iu=ifl; iu(mode)=iv(mode); lim=abs(iu-ref)>1e-9; er=ref-id;
        uu=cl(vf+kpc*er+xi+1j*LF*id,VCMAX); 
        V(j,:)=vm; I(j,:)=abs(ia); P(j,:)=real(S); W(j,:)=60*(1+mode.*dg+~mode.*dpll); Ipk(j,:)=pk; pk(:)=0;
        ur=un; un=real(uu.*exp(1j*(WB*t+th+1.5*WB*Ts)).*[1;conj(a);a]);     % applied at the next sample; angle advanced for the delay
        E=1-0.05*qf+xv; iv=iv+Ts*mode.*(WB/LV*(E-vd-(RV+1j*LV)*iv)); hold_=lim|(vm<.85);
        if o.freeze, dg=dg.*~hold_; end
        if o.freeze>1, iv(mode)=cl(iv(mode),IMAX); end
        th=th+Ts*WB*(mode.*dg+~mode.*max(-.1,min(.1,dpll))); xw=xw+Ts*~mode.*kip.*imag(vd); xi=xi+Ts*kic*WB*er;
        xp=xp+Ts*(~mode&~hold_).*15.*ep; xv=xv+Ts*~hold_.*(15-13*mode).*ev; pf=pf+Ts*fb.*(real(S)-pf); qf=qf+Ts*fb.*(mode.*imag(S)+~mode.*vm-qf);
        vf=vf+(1-exp(-Ts*2*pi*400))*(vd-vf);
    end
    if o.pwm, c=2*abs(2*mod(t/(2*Ts),1)-1)-1; u=VCMAX*sign(ur/VCMAX-c); else, u=ur; end
    u=u-mean(u);
    i1=A11.*ic+A12.*vc+A13.*ig+B11.*u+B12.*e; v1=A21.*ic+A22.*vc+A23.*ig+B21.*u+B22.*e; ig=A31.*ic+A32.*vc+A33.*ig+B31.*u+B32.*e; ic=i1; vc=v1;
    pk=max(pk,max(abs(ic)));
end
r=struct('t',T(1:j),'v',V(1:j,:),'i',I(1:j,:),'p',P(1:j,:),'w',W(1:j,:),'ipk',Ipk(1:j,:));
end
