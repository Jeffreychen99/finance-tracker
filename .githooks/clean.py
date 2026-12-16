import re, sys
source = sys.stdin.buffer.read()
for assignment, empty in [(b'window.HubSceneTracks', b'{}'),
                          (b'globalThis.HubMeleeStartAssets', b'null'),
                          (b'window.HubHuntMembership', b'{}')]:
    source = re.sub(rb'(?m)^;?' + re.escape(assignment) + rb'=.*$', b';'+assignment+b'='+empty+b';', source)
source = re.sub(b'(<template id="eo-auction-catalog">).*?(</template>)',
                rb'\g<1>[]\g<2>', source, flags=re.S)
sys.stdout.buffer.write(source)
