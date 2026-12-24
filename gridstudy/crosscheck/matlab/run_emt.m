% Set part = 1 or 2 first to run only that section. Clear functions after editing: MATLAB caches this file.
% Weak-grid limit and fault ride-through with the abc model. Run from this folder; writes to results/emt/matlab.
out=fullfile(fileparts(mfilename('fullpath')),'..','..','..','results','emt','matlab'); w0=2*pi*60;
o=struct('dt',10e-6,'tend',2.4,'p0',1,'pwm',false,'src',@(t,ph) (1-0.02*(t>=1.2&&t<1.25))*cos(w0*t+ph));
if ~exist('part','var'), part=[1 2]; end
if any(part==1)
% 1. smallest SCR where a 2 % disturbance dies out
S=2.0:0.05:3.6; T=table;
for xr=[5 10 20]
    for h=[5 10 20 0]
        s=S; if h==0, s=1.1:0.1:3; end
        r=emt_abc(h==0,s,xr,max(h,1),o); b=r.t>2.1&r.t<2.35; hp=r.v-movmean(r.v,500);     % ripple left after removing slow drift
        ok=range(hp(b,:))<0.004 & abs(mean(r.p(b,:))-1)<0.05; bad=find(~ok,1,'last');
        if isempty(bad), q=s(1); elseif bad==numel(s), q=NaN; else, q=s(bad+1); end
        T=[T; {h,xr,q,s(1)}]; %#ok<AGROW>
    end
end
T.Properties.VariableNames={'pll_hz','xr','min_stable_scr','tested_down_to'}; writetable(T,fullfile(out,'min_scr.csv')); disp(T)
end
if any(part==2)
% 2. dips, judged 4 s after clearing (the grid-forming plant settles slowly on a strong grid): balanced 0.3 pu, and phase a to zero at the source; averaged bridge, then switching
scr=[3 5 10 2 3 5 10 20]; md=[0 0 0 1 1 1 1 1]; t1=1.9; t2=2.05; o.tend=6.05; D=table;
ev={'three-phase dip to 0.3 pu',@(t,ph)(1-0.7*(t>=t1&&t<t2))*cos(w0*t+ph); 'phase a to ground at the source',@(t,ph)(1-[1;0;0]*(t>=t1&&t<t2)).*cos(w0*t+ph)};
for e=1:2
    for pwm=0:1
        o.src=ev{e,2}; o.pwm=pwm==1; o.dt=10e-6/(1+4*pwm); r=emt_abc(md,scr,10,10,o); k=round(1/60/100e-6); vs=movmean(r.v,k); ps=movmean(r.p,k); po=r.t>=t2; tp=r.t(po)-t2;
        for c=1:numel(scr)
            f=r.t>=t1+.02&r.t<t2; l=r.t>5.85; x=find(~(r.v(po,c)>.9),1,'last'); y=find(~(abs(ps(po,c)-1)<.05),1,'last'); g=@(z) tp(min([z+1 numel(tp)])); if isempty(x),x=0;end; if isempty(y),y=0;end
            D=[D; {ev{e,1},pwm,md(c),scr(c),range(vs(l,c))<.01&&abs(mean(ps(l,c))-1)<.03,max(r.ipk(r.t>1.8,c)),max(r.i(r.t>1.8,c)),mean(r.v(f,c)),min(ps(po,c)),1000*g(x),1000*g(y)}]; %#ok<AGROW>
        end
        writematrix([r.t r.v],fullfile(out,sprintf('wave_event%d_pwm%d.csv',e,pwm)));
    end
end
D.Properties.VariableNames={'event','switching','gfm','scr','rides_through','phase_i_peak','i_peak','v_fault','p_min_after','t_v90_ms','t_p95_ms'}; writetable(D,fullfile(out,'dips.csv')); disp(D)
end
