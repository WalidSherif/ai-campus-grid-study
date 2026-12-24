% Severe fault on the 880 MVA renewable plant and the 288 MVA wind plant at the same bus as a three-phase circuit, written
% separately from stability/fault_emt.py. Nodal solution of the abc network (backward Euler, 1 us), sampled control at
% 100 us with one sample of delay. Plant quantities are per unit on the rating of each plant, network ones on 880 MVA.
% Reads results/emt/fault_plant/case.csv and writes matlab_<case>.csv there. Run from any folder.
out=fullfile(fileparts(mfilename('fullpath')),'..','..','..','results','emt','fault_plant');
T=readtable(fullfile(out,'case.csv'),'ReadRowNames',true); names=T.Properties.VariableNames; R=cell(1,numel(names));
parfor c=1:numel(names)
    p=cell2struct(num2cell(T.(names{c})),T.Properties.RowNames); R{c}=plants(p,3.5,1e-6);
end
for c=1:numel(names)
    writetable(array2table(R{c}(R{c}(:,1)>=1.5,:),'VariableNames',{'t','v','i','p','q','v_poi','i_phase_peak','v_near','i_near'}),fullfile(out,['matlab_' names{c} '.csv']));
    fprintf('%s: %d samples, terminal voltages after clearing up to %.4f and %.4f pu\n',names{c},size(R{c},1),max(R{c}(R{c}(:,1)>T{'t_off',names{c}},[2 8])));
end

function r=plants(p,tend,dt)
w=2*pi*60; Ts=100e-6; ns=round(Ts/dt); N=round(tend/dt); a=exp(2j*pi/3); RD=.15; H=2;                 % H: number of plants
sh=[1 p.share2]; rt=[p.r_tr p.r_tr2]; xt=[p.x_tr p.x_tr2]; P0=[p.p0 p.p02]; Q0=[p.q0 p.q02]; Vr=[p.vref p.vref2]; th=[0 p.th2];
rot=[1;conj(a);a]; sv=@(x) 2/3*[1 a conj(a)]*x;                       % space vector of three phase values
gl=@(rr,x) 1./(rr+x/w/dt); C=p.cf/w;                                  % backward Euler branch conductances
Gf=gl(p.rf,p.xf); Gt=gl(rt,xt); Gg=gl(p.r_grid,p.x_grid); Gl=gl(p.r_line,p.x_line); Gx=gl(p.r_fault,p.x_fault); Gc=1/(RD+dt/C);
kf=p.xf/w/dt; kt=xt/w/dt; kg=p.x_grid/w/dt; kl=p.x_line/w/dt; kx=p.x_fault/w/dt;
[iff,it]=deal(zeros(3,H)); [ig,il,ix]=deal(zeros(3,1)); un=real(rot*(Vr.*exp(1j*th))); vc=un; ur=un; flt=false(3,1); lin=true(3,1); M=ymat(flt,lin);
iP=3*H+(1:3); iN=3*H+4; v=zeros(iN,1); v(1:3*H)=un(:);
n=0; r=nan(floor(N/ns)+1,9); pk=0; xw=zeros(1,H); vm=Vr; vh=Vr; iqr=Q0./Vr; ipr=P0./Vr; vff=complex(Vr); xi=complex(zeros(1,H)); lowest=inf(1,H); done=false(1,H); left=zeros(1,H);
lim=@(x,m) max(-m,min(m,x)); wc=2*pi*p.wc; ff=2*pi*p.ff;
for k=0:N-1
    t=k*dt; pk=max(pk,max(abs(iff(:,1))));
    if mod(k,ns)==0                                                   % control
        n=n+1; r(n,1)=t;
        for h=1:H
            vt=sv(v(3*h-2:3*h)); ic=sv(iff(:,h)); d=exp(-1j*(w*t+th(h))); vd=vt*d; id=ic*d; va=abs(vt); S=vt*conj(ic);
            if h==1, r(n,2:7)=[va abs(ic) real(S) imag(vt*conj(sv(it(:,1)))) abs(sv(v(iP))) pk]; pk=0; else, r(n,8:9)=[va abs(ic)]; end
            on=va>=p.vfrz; dw=lim(on*p.kppll*imag(vd)+xw(h),p.wmax);
            e=Vr(h)-vm(h); if p.quick==1, e=Vr(h)-max(vm(h),vh(h)); end
            e=sign(e)*max(abs(e)-p.db,0);
            iq=lim(iqr(h)+lim(p.k*e,p.iqmax)-p.khv*max(vh(h)-p.volim,0),p.imax); ip=lim(ipr(h),sqrt(p.imax^2-iq^2));
            ref=ip-1j*iq+1j*p.cf*vm(h); ref=ref*min(1,p.imax/max(abs(ref),1e-9)); er=ref-id;
            u=vff(h)+wc*p.xf/w*er+xi(h)+1j*p.xf*id; sat=abs(u)>p.vcmax; u=u*min(1,p.vcmax/abs(u));
            ur(:,h)=un(:,h); un(:,h)=real(u*exp(1j*(w*t+th(h)+1.5*w*Ts))*rot);
            vl=max(vm(h),.01); want=lim(P0(h)/vl,p.imax);
            if vm(h)<=.4, want=0; elseif vm(h)<p.brkpt, want=lim(want,(vm(h)-.4)*1.22/(p.brkpt-.4)); end
            if va>p.vdip && va<p.vup, iqr(h)=iqr(h)+Ts*(Q0(h)/vl-iqr(h))/p.tiq; end
            ipr(h)=ipr(h)+Ts*min((want-ipr(h))/p.te,p.ramp); if ~sat, xi(h)=xi(h)+Ts*wc*p.rf*20*er; end
            if on && abs(xw(h))<p.wmax, xw(h)=xw(h)+Ts*p.kipll*imag(vd); end
            th(h)=th(h)+Ts*dw; tm=p.trv; if left(h)>1e-9, tm=p.thv; end
            vm(h)=vm(h)+(1-exp(-Ts/tm))*(va-vm(h)); vh(h)=vh(h)+(1-exp(-Ts/p.thv))*(va-vh(h)); vff(h)=vff(h)+(1-exp(-Ts*ff))*(vd-vff(h));
            if p.quick==2                                             % one withdrawal per dip, when the voltage returns
                low=vh(h)<p.vdip; back=~done(h) && ((low && vh(h)>min(lowest(h),vh(h))+p.vrise) || (~low && isfinite(lowest(h))));
                left(h)=max(left(h)-Ts,0); if back, vm(h)=max(vm(h),Vr(h)); left(h)=p.twin; end          % the slow filter follows fast for this time
                if low, lowest(h)=min(lowest(h),vh(h)); done(h)=done(h)||back; else, lowest(h)=inf; done(h)=false; end
            end
        end
    end
    t=t+dt; f0=flt; l0=lin;                                           % network at the end of the step
    if k+1==round(p.t_on/dt), flt(:)=true; end
    e1=real((p.e_grid_re+1j*p.e_grid_im)*exp(1j*w*t)*rot); e2=real((p.e_line_re+1j*p.e_line_im)*exp(1j*w*t)*rot); u=ur-sum(ur,1)/3;
    if any(flt~=f0), M=ymat(flt,lin); end
    hf=Gf*kf*iff; ht=it.*(Gt.*kt); hg=Gg*kg*ig; hl=Gl*kl*il.*lin; hx=Gx*kx*ix.*flt;
    A=Gf*u+hf+Gc*vc-ht; v=M*[A(:); ht*sh.'-hg+Gg*e1-hl+Gl*e2.*lin-hx; sum(hx)]; vT=reshape(v(1:3*H),3,H); vP=v(iP);
    ic1=Gc*(vT-vc); vc=vc+dt/C*ic1; iff=Gf*(u-vT)+hf; it=(vT-vP).*Gt+ht; ig=Gg*(vP-e1)+hg;
    l1=(Gl*(vP-e2)+hl).*lin; x1=(Gx*(vP-v(iN))+hx).*flt;
    if t>=p.t_off                                                     % each phase opens at its own current zero
        flt=flt&~(x1.*ix<=0); lin=lin&~(l1.*il<=0);
        if nnz(flt)==1, flt(:)=false; end
        if any(flt~=f0)||any(lin~=l0), M=ymat(flt,lin); end
    end
    il=l1.*lin; ix=x1.*flt;
end
r=r(1:n,:);
    function Y=ymat(s,q)
        L=3*H+4; Y=zeros(L);
        for m=1:3
            g=3*H+m; Y(g,g)=Gg+Gl*q(m)+Gx*s(m); Y(g,L)=-Gx*s(m); Y(L,g)=-Gx*s(m);
            for b=1:H
                j=3*b-3+m; Y(j,j)=Gf+Gc+Gt(b); Y(j,g)=-Gt(b); Y(g,j)=-sh(b)*Gt(b); Y(g,g)=Y(g,g)+sh(b)*Gt(b);
            end
        end
        Y(L,L)=Gx*sum(s)+1e-7; Y=inv(Y);
    end
end
