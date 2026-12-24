!======================================================================
! Battery plant control for the PSCAD case bess_weakgrid.pscx.
! Same ratings, gains, limits and 100 us sampling with one sample of
! delay as gridstudy/crosscheck/matlab/emt_abc.m. PSCAD solves the circuit; this
! file holds the digital control, the two source voltages and the
! settings. Each line of bess.in is one run (PSCAD multiple run), so one
! build serves every case. Per unit: 28.169 kV and 4.7333 kA phase peak.
!======================================================================
      SUBROUTINE BESS_SET(NRUN,NTOT)
! Settings of run NRUN; NTOT returns the number of runs in the file
      IMPLICIT NONE
      INTEGER NRUN,NTOT,I,JM,JP,JE
      REAL A1,A2,A3,A4,A5
      INTEGER MODE,IPWM,IEV,IOK
      REAL SCR,XR,PLL,T1,T2
      COMMON /BESSIN/ SCR,XR,PLL,T1,T2,MODE,IPWM,IEV
      SAVE /BESSIN/
! defaults: grid-following, SCR 3, X/R 10, PLL 10 Hz, balanced dip
      MODE = 0
      SCR = 3.0
      XR = 10.0
      PLL = 10.0
      IPWM = 0
      IEV = 1
      T1 = 1.9
      T2 = 2.05
      OPEN(UNIT=77,FILE='bess.in',STATUS='OLD',IOSTAT=IOK)
      IF (IOK .NE. 0) THEN
        OPEN(UNIT=77,FILE='../bess.in',STATUS='OLD',IOSTAT=IOK)
      ENDIF
      NTOT = 1
      IF (IOK .EQ. 0) THEN
        I = 0
   10   READ(77,*,END=20) JM,A1,A2,A3,JP,JE,A4,A5
        I = I+1
        IF (I .EQ. NRUN) THEN
          MODE = JM
          SCR = A1
          XR = A2
          PLL = A3
          IPWM = JP
          IEV = JE
          T1 = A4
          T2 = A5
        ENDIF
        GOTO 10
   20   CLOSE(77)
        NTOT = MAX(1,I)
      ENDIF
      RETURN
      END
!======================================================================
      SUBROUTINE BESS_GRID(R,L)
! Grid resistance (ohm) and inductance (H) for the chosen SCR and X/R
      IMPLICIT NONE
      INTEGER MODE,IPWM,IEV,NRUN,NTOT,KLAST
      COMMON /BESSRUN/ KLAST
      DATA KLAST /0/
      REAL SCR,XR,PLL,T1,T2,R,L,RPU
      COMMON /BESSIN/ SCR,XR,PLL,T1,T2,MODE,IPWM,IEV
! PSCAD sets the network before it advances its own run counter, so the
! run number is the last run that started, plus one
      NRUN = KLAST+1
      CALL BESS_SET(NRUN,NTOT)
      RPU = 1.0/SCR/SQRT(1.0+XR*XR)
      R = RPU*34.5**2/200.0
      L = R*XR/(2.0*3.14159265358979*60.0)
! the values really used, checked against bess.in when results are read
      OPEN(UNIT=79,FILE='grid.csv',STATUS='UNKNOWN',POSITION='APPEND')
      WRITE(79,95) NRUN,SCR,XR,R,L
   95 FORMAT(I5,4(',',E15.8))
      CLOSE(79)
      RETURN
      END
!======================================================================
      SUBROUTINE BESS_CTRL(NRUN,NTOT,T,DT,VAK,VBK,VCK,AIA,AIB,AIC, &
     &                     UA,UB,UC,EA,EB,EC,VMO,IMO,PO,FO)
      IMPLICIT NONE
      REAL T,DT,VAK,VBK,VCK,AIA,AIB,AIC
      REAL UA,UB,UC,EA,EB,EC,VMO,IMO,PO,FO
      INTEGER NRUN,NTOT,NT
      INTEGER KLAST
      COMMON /BESSRUN/ KLAST
      REAL IPK
      CHARACTER*12 FNAME
      INTEGER MODE,IPWM,IEV
      REAL SCR,XR,PLL,T1,T2
      COMMON /BESSIN/ SCR,XR,PLL,T1,T2,MODE,IPWM,IEV
      REAL PI,WB,VB,IB,TS,LF,RF,RDUM,IMAX,VCMAX,RV,LV
      PARAMETER (PI=3.14159265358979323846, WB=2.0*PI*60.0)
      PARAMETER (TS=100.0E-6, LF=0.15, RF=0.005, IMAX=1.2, VCMAX=1.3)
      PARAMETER (RV=0.1, LV=0.3)
      REAL TH,XW,XP,XV,PF,QF,UN(3),UR(3),PH(3),E(3),U(3)
      COMPLEX XI,VF,IV,A,J,VA,CA,R0,VD,CD,S,IFL,REF,ER,UU,IU,ROT(3)
      REAL VM,PREF,EP,EV,DPLL,DG,Q,DM,IDL,KPP,KIP,KPC,KIC,FB,C,X
      REAL W0,HOLD,SV
      INTEGER K,N
      LOGICAL LIM
      SAVE TH,XW,XP,XV,PF,QF,UN,UR,XI,VF,IV,NT,N,IPK,VM,S,CA,DPLL,DG
!
      VB = 34.5*SQRT(2.0/3.0)
      IB = 200.0/34.5*SQRT(2.0/3.0)
      J = CMPLX(0.0,1.0)
      A = CMPLX(-0.5,SQRT(3.0)/2.0)
      PH(1) = 0.0
      PH(2) = -2.0*PI/3.0
      PH(3) = 2.0*PI/3.0
! every run starts here again at time zero
      IF (T .LT. 0.5*DT) THEN
        CALL BESS_SET(NRUN,NT)
        KLAST = NRUN
        N = -1
        IPK = 0.0
! PSCAD keeps only the last run, so each run also writes its own file
        IF (NT .GT. 1) THEN
          CLOSE(78)
          WRITE(FNAME,'(A4,I4.4,A4)') 'run_',NRUN,'.csv'
          OPEN(UNIT=78,FILE=FNAME,STATUS='UNKNOWN')
        ENDIF
        TH = 0.0
        XW = 0.0
        XP = 0.0
        XV = 0.0
        PF = 0.0
        QF = 0.0
        IF (MODE .EQ. 0) QF = 1.0
        XI = CMPLX(0.0,0.0)
        VF = CMPLX(1.0,0.0)
        IV = CMPLX(0.0,0.0)
        DO K = 1,3
          UN(K) = COS(PH(K))
          UR(K) = UN(K)
        ENDDO
      ENDIF
      FB = 2.0*PI*30.0
      IF (MODE .EQ. 1) FB = 2.0*PI*5.0
!
! ---- grid voltage behind the grid impedance, with the chosen event
! IEV 0: 2 % step for 50 ms, 1: dip to 0.3 pu, 2: phase a to zero
      DO K = 1,3
        X = 1.0
        IF (T.GE.T1 .AND. T.LT.T2) THEN
          IF (IEV .EQ. 0) X = 0.98
          IF (IEV .EQ. 1) X = 0.3
          IF (IEV .EQ. 2 .AND. K .EQ. 1) X = 0.0
        ENDIF
        E(K) = X*COS(WB*T+PH(K))
      ENDDO
      X = (E(1)+E(2)+E(3))/3.0
      EA = VB*(E(1)-X)
      EB = VB*(E(2)-X)
      EC = VB*(E(3)-X)
!
! ---- sampled control, every 100 us
      IPK = MAX(IPK,ABS(AIA)/IB,ABS(AIB)/IB,ABS(AIC)/IB)
      IF (INT((T+0.5*DT)/TS) .GT. N) THEN
        N = INT((T+0.5*DT)/TS)
        VA = 2.0/3.0*(VAK+A*VBK+CONJG(A)*VCK)/VB
        CA = 2.0/3.0*(AIA+A*AIB+CONJG(A)*AIC)/IB
        R0 = EXP(-J*(WB*T+TH))
        VD = VA*R0
        CD = CA*R0
        S = VA*CONJG(CA)
        VM = ABS(VA)
        IF (NT.GT.1 .AND. T.GE.1.0) WRITE(78,90) T,VM,ABS(CA),REAL(S),IPK
   90   FORMAT(F8.4,4(',',F9.5))
        IPK = 0.0
        PREF = MIN(1.0,T/0.4)
        EP = PREF-PF
        W0 = 2.0*PI*PLL
        KPP = 2.0*0.7*W0/WB
        KIP = W0*W0/WB
        KPC = 2.0*PI*300.0*LF/WB
        KIC = 2.0*PI*300.0*RF/WB*20.0
        DPLL = KPP*AIMAG(VD)+XW
        DG = 0.01*EP
        IF (MODE .EQ. 1) THEN
          EV = 1.0-VM
          IU = IV
          REF = IV*MIN(1.0,IMAX/MAX(ABS(IV),1.0E-9))
        ELSE
          EV = 1.0-QF
          IFL = (0.3*EP+XP)-J*(2.0*EV+XV)
          Q = MAX(-IMAX,MIN(IMAX,AIMAG(IFL)))
          DM = SQRT(MAX(IMAX**2-Q**2,0.0))
          IDL = MAX(-DM,MIN(DM,REAL(IFL)))
          REF = CMPLX(IDL,Q)
          IU = IFL
        ENDIF
        LIM = ABS(IU-REF) .GT. 1.0E-9
        ER = REF-CD
        UU = VF+KPC*ER+XI+J*LF*CD
        UU = UU*MIN(1.0,VCMAX/MAX(ABS(UU),1.0E-9))
        ROT(1) = CMPLX(1.0,0.0)
        ROT(2) = CONJG(A)
        ROT(3) = A
        DO K = 1,3
          UR(K) = UN(K)
          UN(K) = REAL(UU*EXP(J*(WB*T+TH+1.5*WB*TS))*ROT(K))
        ENDDO
        HOLD = 1.0
        IF (LIM .OR. VM .LT. 0.85) HOLD = 0.0
        IF (MODE .EQ. 1) THEN
          SV = 1.0-0.05*QF+XV
          IV = IV+TS*WB/LV*(SV-VD-(RV+J*LV)*IV)
          TH = TH+TS*WB*DG
          XV = XV+TS*HOLD*2.0*EV
        ELSE
          TH = TH+TS*WB*MAX(-0.1,MIN(0.1,DPLL))
          XW = XW+TS*KIP*AIMAG(VD)
          XP = XP+TS*HOLD*15.0*EP
          XV = XV+TS*HOLD*15.0*EV
        ENDIF
        XI = XI+TS*KIC*WB*ER
        PF = PF+TS*FB*(REAL(S)-PF)
        IF (MODE .EQ. 1) THEN
          QF = QF+TS*FB*(AIMAG(S)-QF)
        ELSE
          QF = QF+TS*FB*(VM-QF)
        ENDIF
        VF = VF+(1.0-EXP(-TS*2.0*PI*400.0))*(VD-VF)
      ENDIF
!
! ---- converter bridge: averaged, or two-level PWM at 5 kHz
      C = T/(2.0*TS)
      C = 2.0*ABS(2.0*(C-INT(C))-1.0)-1.0
      DO K = 1,3
        U(K) = UR(K)
        IF (IPWM .EQ. 1) U(K) = SIGN(VCMAX,UR(K)/VCMAX-C)
      ENDDO
      X = (U(1)+U(2)+U(3))/3.0
      UA = VB*(U(1)-X)
      UB = VB*(U(2)-X)
      UC = VB*(U(3)-X)
      NTOT = NT
      VMO = VM
      IMO = ABS(CA)
      PO = REAL(S)
      FO = 60.0*(1.0+DPLL)
      IF (MODE .EQ. 1) FO = 60.0*(1.0+DG)
      RETURN
      END
